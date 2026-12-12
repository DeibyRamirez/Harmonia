"""Crew Pool - Control de concurrencia y prioridad de crews.

Principios:
- Single Responsibility: Solo gestiona scheduling/concurrencia, no ejecuta lógica de crew
- Singleton: Un pool global por proceso (protege RAM del sistema)
- Dependency Inversion: Depende de `ejecutar_flujo` como callable inyectable (testeable)
- Open/Closed: Nuevos modos de ejecución sin tocar la API pública del pool

Arquitectura:
- `asyncio.PriorityQueue` con N workers (N = max_concurrent)
- Prioridad: mayor número = se ejecuta antes (default 0)
- Cada job tiene un `asyncio.Event` para long-poll (`wait()`)

Motivación: llama3.2:3b en CPU consume ~2-4GB por crew. Ejecutar N crews en
paralelo puede agotar los 16GB de RAM. El pool limita a `max_concurrent`.
"""
from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from loguru import logger

from src.config.settings import settings


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class CrewJob:
    """Job de ejecución de crew dentro del pool."""
    job_id: str
    tema: str
    pipeline: str
    config: Dict[str, Any] = field(default_factory=dict)
    priority: int = 0
    status: JobStatus = JobStatus.PENDING
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    @property
    def duration_seconds(self) -> Optional[float]:
        if not self.started_at:
            return None
        end = self.completed_at or datetime.utcnow()
        return (end - self.started_at).total_seconds()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "job_id": self.job_id,
            "tema": self.tema,
            "pipeline": self.pipeline,
            "config": self.config,
            "priority": self.priority,
            "status": self.status.value,
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "duration_seconds": round(self.duration_seconds, 1) if self.duration_seconds else None,
        }


class CrewPool:
    """Pool de crews - Singleton con priority queue + workers asyncio.

    Uso:
        job = await crew_pool.submit("Tema", pipeline="standard", priority=5)
        job = await crew_pool.wait(job.job_id, timeout=3600)
        print(job.status, job.result)

    Inyección para tests:
        CrewPool._instance = None
        pool = CrewPool(max_concurrent=1, runner=lambda tema, pipeline, config: {...})
    """

    _instance: Optional["CrewPool"] = None
    _initialized: bool = False

    def __new__(cls, *args, **kwargs) -> "CrewPool":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(
        self,
        max_concurrent: Optional[int] = None,
        runner: Optional[Callable[..., Dict[str, Any]]] = None,
    ):
        if CrewPool._initialized:
            return

        self.max_concurrent = max_concurrent or getattr(
            settings, "crew_pool_max_concurrent", 2
        )
        self._runner = runner  # None = usar ejecutar_flujo lazy
        self._queue: Optional[asyncio.PriorityQueue] = None
        self._workers: List[asyncio.Task] = []
        self._executor: Optional[ThreadPoolExecutor] = None
        self._events: Dict[str, asyncio.Event] = {}
        self._jobs: Dict[str, CrewJob] = {}
        self._seq = 0
        self._closed = False

        CrewPool._initialized = True
        logger.info(f"CrewPool initialized (max_concurrent={self.max_concurrent})")

    # ============================================
    # Lazy resources (creados en event loop)
    # ============================================
    def _ensure_resources(self) -> None:
        if self._queue is None:
            self._queue = asyncio.PriorityQueue()
        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=self.max_concurrent,
                thread_name_prefix="crew-worker",
            )
        if not self._workers:
            for idx in range(self.max_concurrent):
                self._workers.append(asyncio.create_task(self._worker(idx)))

    def _resolve_runner(self) -> Callable[..., Dict[str, Any]]:
        if self._runner is not None:
            return self._runner

        # Import lazy: evita cargar crewai al importar el módulo
        from src.crews.flujo_principal import ejecutar_flujo

        def _run(tema: str, pipeline: str, config: Dict[str, Any]) -> Dict[str, Any]:
            return ejecutar_flujo(tema, pipeline=pipeline, config=config)

        return _run

    # ============================================
    # Public API
    # ============================================
    async def submit(
        self,
        tema: str,
        pipeline: str = "standard",
        config: Optional[Dict[str, Any]] = None,
        priority: int = 0,
    ) -> CrewJob:
        """Encola un crew (mayor priority = antes) y retorna el job inmediatamente."""
        if self._closed:
            logger.info("CrewPool reabierto tras shutdown")
            self._closed = False

        self._ensure_resources()
        assert self._queue is not None

        job = CrewJob(
            job_id=str(uuid.uuid4())[:8],
            tema=tema,
            pipeline=pipeline,
            config=config or {},
            priority=priority,
        )
        self._jobs[job.job_id] = job
        self._events[job.job_id] = asyncio.Event()
        self._seq += 1
        # -priority: heap ordena ascendente -> mayor prioridad sale primero
        await self._queue.put((-priority, self._seq, job.job_id))

        logger.debug(
            f"CrewPool: job {job.job_id} encolado "
            f"(pipeline={pipeline}, priority={priority})"
        )
        return job

    async def wait(self, job_id: str, timeout: Optional[float] = None) -> CrewJob:
        """Espera a que un job termine. Retorna el job actualizado."""
        job = self._jobs.get(job_id)
        if job is None:
            raise KeyError(f"Job no encontrado: {job_id}")

        event = self._events.get(job_id)
        if event is None or job.status in (
            JobStatus.COMPLETED,
            JobStatus.FAILED,
            JobStatus.CANCELLED,
        ):
            return job

        try:
            await asyncio.wait_for(event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning(f"CrewPool: timeout esperando job {job_id}")
        return self._jobs[job_id]

    def get(self, job_id: str) -> Optional[CrewJob]:
        return self._jobs.get(job_id)

    def list_jobs(self, status: Optional[JobStatus] = None, limit: int = 50) -> List[CrewJob]:
        jobs = list(self._jobs.values())
        if status is not None:
            jobs = [j for j in jobs if j.status == status]
        jobs.sort(key=lambda j: j.created_at, reverse=True)
        return jobs[:limit]

    def cancel(self, job_id: str) -> bool:
        """Cancela un job pendiente o en ejecución (best-effort).

        - Pendiente: el worker lo salta al desencolar.
        - En ejecución: el thread sigue hasta terminar (Python no permite matarlo),
          pero el resultado se descarta y `wait()` retorna de inmediato.
        """
        job = self._jobs.get(job_id)
        if job is None:
            return False
        if job.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED):
            return False

        job.status = JobStatus.CANCELLED
        job.completed_at = datetime.utcnow()
        event = self._events.pop(job_id, None)
        if event is not None:
            event.set()
        logger.info(f"CrewPool: job {job_id} cancelado")
        return True

    def stats(self) -> Dict[str, Any]:
        counts: Dict[str, int] = {s.value: 0 for s in JobStatus}
        for job in self._jobs.values():
            counts[job.status.value] += 1
        return {
            "max_concurrent": self.max_concurrent,
            "total_jobs": len(self._jobs),
            "queue_size": self._queue.qsize() if self._queue is not None else 0,
            "by_status": counts,
        }

    async def shutdown(self) -> None:
        """Cancela workers y libera resources."""
        self._closed = True

        for worker in self._workers:
            worker.cancel()
        self._workers.clear()

        if self._queue is not None:
            # Despertar waits pendientes
            while not self._queue.empty():
                try:
                    self._queue.get_nowait()
                    self._queue.task_done()
                except asyncio.QueueEmpty:
                    break

        for event in self._events.values():
            event.set()
        self._events.clear()

        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)
            self._executor = None
        self._queue = None
        logger.info("CrewPool shutdown")

    # ============================================
    # Internal
    # ============================================
    async def _worker(self, worker_idx: int) -> None:
        assert self._queue is not None
        logger.debug(f"CrewPool: worker {worker_idx} iniciado")

        while True:
            _, _, job_id = await self._queue.get()
            try:
                job = self._jobs.get(job_id)
                if job is None or job.status == JobStatus.CANCELLED:
                    continue

                await self._run_job(job)
            finally:
                self._queue.task_done()

    async def _run_job(self, job: CrewJob) -> None:
        job.status = JobStatus.RUNNING
        job.started_at = datetime.utcnow()
        logger.info(f"CrewPool: ejecutando job {job.job_id} ({job.pipeline})")

        try:
            loop = asyncio.get_running_loop()
            runner = self._resolve_runner()
            result = await loop.run_in_executor(
                self._executor,
                lambda: runner(job.tema, job.pipeline, job.config),
            )

            if job.status != JobStatus.CANCELLED:
                job.result = result
                job.status = JobStatus.COMPLETED
                logger.info(f"CrewPool: job {job.job_id} completado")
        except asyncio.CancelledError:
            if job.status != JobStatus.CANCELLED:
                job.status = JobStatus.CANCELLED
            logger.info(f"CrewPool: job {job.job_id} cancelado durante ejecución")
            raise
        except Exception as e:
            if job.status != JobStatus.CANCELLED:
                job.error = str(e)
                job.status = JobStatus.FAILED
                logger.error(f"CrewPool: job {job.job_id} falló: {e}")
        finally:
            if job.completed_at is None:
                job.completed_at = datetime.utcnow()
            event = self._events.pop(job.job_id, None)
            if event is not None:
                event.set()


# ============================================
# Instancia global singleton
# ============================================
crew_pool = CrewPool()
