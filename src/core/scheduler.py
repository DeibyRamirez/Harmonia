"""Scheduler - Programación temporal de crews sin dependencias externas.

Principios:
- Single Responsibility: Solo decide CUÁNDO lanzar, no cómo ejecutar
- Dependency Inversion: Delega ejecución al CrewPool (inyectable)
- Open/Closed: Soporta one-shot, intervalo y cron sin cambiar la API
- Singleton: Un scheduler global por proceso

Implementación: heap binario (heapq) sobre timestamps + task asyncio de polling.

Soporta:
- One-shot: `schedule_in(delay, ...)` o `schedule_at(run_at, ...)`
- Recurrente por intervalo: `interval_seconds=N` (el siguiente run empieza
  cuando termina el anterior -> sin solapamiento en CPU)
- Cron: `schedule_cron("*/30 * * * *", ...)` — 5 campos estándar
  (minuto hora día mes día_semana), con soporte `*`, `*/n`, `a-b`, `a-b/n`, listas.
  Día de semana: 0=Domingo ... 6=Sábado (como cron clásico).
- Retry con backoff exponencial: `max_retries`, `retry_backoff_seconds`
"""
from __future__ import annotations

import asyncio
import heapq
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Set

from loguru import logger

from src.core.crew_pool import CrewPool, JobStatus, crew_pool


def _epoch_utc(dt: datetime) -> float:
    """Epoch de un datetime, tratando naive como UTC (consistente con utcnow()).

    OJO: `naive_datetime.timestamp()` interpreta naive como hora LOCAL.
    Como todo el sistema trabaja en UTC naive, hay que forzar tzinfo=UTC
    para comparar contra `time.time()`.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).timestamp()
    return dt.timestamp()


# ============================================
# Cron Parser (5 campos, sin dependencias)
# ============================================
_CRON_RANGES = (
    (0, 59),   # minuto
    (0, 23),   # hora
    (1, 31),   # día del mes
    (1, 12),   # mes
    (0, 6),    # día de semana (0=Domingo)
)


def _parse_cron_field(field_expr: str, low: int, high: int) -> Set[int]:
    """Parsea un campo cron: '*', '*/n', 'a', 'a-b', 'a-b/n', 'a,b,c'."""
    values: Set[int] = set()

    for part in field_expr.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"Campo cron vacío en: {field_expr!r}")

        step = 1
        if "/" in part:
            base, step_str = part.split("/", 1)
            step = int(step_str)
            if step <= 0:
                raise ValueError(f"Step cron inválido: {part!r}")
        else:
            base = part

        if base == "*":
            start, end = low, high
        elif "-" in base:
            start_str, end_str = base.split("-", 1)
            start, end = int(start_str), int(end_str)
        else:
            start = end = int(base)

        if start < low or end > high or start > end:
            raise ValueError(
                f"Rango cron fuera de límites ({low}-{high}): {part!r}"
            )

        values.update(range(start, end + 1, step))

    return values


def parse_cron(expression: str) -> Dict[str, Set[int]]:
    """Valida y parsea una expresión cron de 5 campos.

    Formato: "minuto hora día_mes mes día_semana"
    Ejemplo: "*/15 9-18 * * 1-5" = cada 15 min, 9-18h, L-V.
    """
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError(
            f"Cron debe tener 5 campos (min hora día mes día_semana): {expression!r}"
        )

    parsed = {}
    for name, field_expr, (low, high) in zip(
        ("minute", "hour", "day", "month", "weekday"), fields, _CRON_RANGES
    ):
        parsed[name] = _parse_cron_field(field_expr, low, high)
    return parsed


def cron_matches(expression: str, dt: datetime) -> bool:
    """True si `dt` (naive UTC) coincide con la expresión cron."""
    c = parse_cron(expression)
    # cron clásico: 0=Domingo; datetime.weekday(): 0=Lunes -> convertir
    cron_weekday = (dt.weekday() + 1) % 7
    return (
        dt.minute in c["minute"]
        and dt.hour in c["hour"]
        and dt.day in c["day"]
        and dt.month in c["month"]
        and cron_weekday in c["weekday"]
    )


def next_cron_time(expression: str, after: datetime, max_days: int = 366) -> datetime:
    """Siguiente ocurrencia cron después de `after` (exclusivo). Naive UTC."""
    parsed = parse_cron(expression)
    candidate = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    limit = candidate + timedelta(days=max_days)

    while candidate <= limit:
        cron_weekday = (candidate.weekday() + 1) % 7

        # Optimización: si mes/día/hora no coinciden, saltar
        if candidate.month not in parsed["month"]:
            # ir al primer día del mes siguiente
            next_month = (candidate.replace(day=1) + timedelta(days=32)).replace(
                day=1, hour=0, minute=0
            )
            candidate = next_month
            continue
        if candidate.day not in parsed["day"] or cron_weekday not in parsed["weekday"]:
            candidate = (candidate + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if candidate.hour not in parsed["hour"]:
            candidate = (candidate + timedelta(hours=1)).replace(minute=0)
            continue
        if candidate.minute not in parsed["minute"]:
            candidate += timedelta(minutes=1)
            continue
        return candidate

    raise ValueError(
        f"Cron {expression!r} sin ocurrencias en {max_days} días desde {after.isoformat()}"
    )


# ============================================
# Model
# ============================================
@dataclass
class ScheduledJob:
    """Entrada de programación (one-shot, intervalo o cron)."""
    schedule_id: str
    tema: str
    pipeline: str
    config: Dict[str, Any]
    run_at: datetime
    interval_seconds: Optional[int] = None  # None = no recurrente por intervalo
    cron: Optional[str] = None              # Alternativa a interval/delay
    priority: int = 0                       # Mayor = antes en el pool
    max_retries: int = 0                    # Reintentos en caso de fallo
    retry_backoff_seconds: int = 60         # Backoff base (exponencial)
    last_job_id: Optional[str] = None
    runs: int = 0
    attempts: int = 0                       # Reintentos consumidos
    cancelled: bool = False                 # Cancelado por el usuario
    completed: bool = False                 # One-shot ya terminó (éxito o fallo final)
    created_at: datetime = field(default_factory=datetime.utcnow)

    @property
    def recurring(self) -> bool:
        return self.interval_seconds is not None or self.cron is not None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schedule_id": self.schedule_id,
            "tema": self.tema,
            "pipeline": self.pipeline,
            "config": self.config,
            "run_at": self.run_at.isoformat(),
            "interval_seconds": self.interval_seconds,
            "cron": self.cron,
            "priority": self.priority,
            "max_retries": self.max_retries,
            "retry_backoff_seconds": self.retry_backoff_seconds,
            "last_job_id": self.last_job_id,
            "runs": self.runs,
            "attempts": self.attempts,
            "cancelled": self.cancelled,
            "completed": self.completed,
            "created_at": self.created_at.isoformat(),
        }


class CrewScheduler:
    """Scheduler asyncio - Singleton.

    Uso:
        scheduler.start()                       # dentro del event loop (API lifespan)
        entry = scheduler.schedule_in(60, "Tema", pipeline="research_only")
        entry = scheduler.schedule_cron("0 9 * * 1-5", "Reporte diario")
        entries = scheduler.list_scheduled()
        scheduler.cancel(entry.schedule_id)
        await scheduler.stop()
    """

    _instance: Optional["CrewScheduler"] = None
    _initialized: bool = False

    def __new__(cls, *args, **kwargs) -> "CrewScheduler":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self, pool: Optional[CrewPool] = None, poll_seconds: float = 1.0):
        if CrewScheduler._initialized:
            return
        self._pool = pool or crew_pool
        self._poll_seconds = poll_seconds
        self._heap: List[tuple] = []  # (timestamp, schedule_id)
        self._scheduled: Dict[str, ScheduledJob] = {}
        self._awaiting: Dict[str, str] = {}  # schedule_id -> job_id en curso
        self._task: Optional[asyncio.Task] = None
        self._running = False
        CrewScheduler._initialized = True
        logger.info("CrewScheduler initialized")

    # ============================================
    # Lifecycle
    # ============================================
    def start(self) -> None:
        """Arranca loop de polling (requiere event loop running)."""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("CrewScheduler started")

    async def stop(self) -> None:
        """Detiene loop de polling (no cancela entries programadas)."""
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("CrewScheduler stopped")

    @property
    def running(self) -> bool:
        return self._running

    # ============================================
    # Scheduling API
    # ============================================
    def schedule_in(
        self,
        delay_seconds: float,
        tema: str,
        pipeline: str = "standard",
        config: Optional[Dict[str, Any]] = None,
        interval_seconds: Optional[int] = None,
        priority: int = 0,
        max_retries: int = 0,
        retry_backoff_seconds: int = 60,
    ) -> ScheduledJob:
        """Programa ejecución dentro de N segundos (opcionalmente recurrente)."""
        run_at = datetime.utcnow() + timedelta(seconds=delay_seconds)
        return self.schedule_at(
            run_at, tema, pipeline, config, interval_seconds,
            priority=priority, max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
        )

    def schedule_at(
        self,
        run_at: datetime,
        tema: str,
        pipeline: str = "standard",
        config: Optional[Dict[str, Any]] = None,
        interval_seconds: Optional[int] = None,
        priority: int = 0,
        max_retries: int = 0,
        retry_backoff_seconds: int = 60,
    ) -> ScheduledJob:
        """Programa ejecución en una fecha/hora específica (UTC)."""
        if interval_seconds is not None and interval_seconds < 5:
            raise ValueError("interval_seconds debe ser >= 5 para evitar spam")

        entry = ScheduledJob(
            schedule_id=str(uuid.uuid4())[:8],
            tema=tema,
            pipeline=pipeline,
            config=config or {},
            run_at=run_at,
            interval_seconds=interval_seconds,
            priority=priority,
            max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
        )
        self._register(entry)
        logger.debug(
            f"Scheduler: {entry.schedule_id} programado para {run_at.isoformat()}"
            + (f" cada {interval_seconds}s" if interval_seconds else "")
        )
        return entry

    def schedule_cron(
        self,
        expression: str,
        tema: str,
        pipeline: str = "standard",
        config: Optional[Dict[str, Any]] = None,
        priority: int = 0,
        max_retries: int = 0,
        retry_backoff_seconds: int = 60,
    ) -> ScheduledJob:
        """Programa ejecución recurrente por expresión cron (UTC)."""
        next_run = next_cron_time(expression, datetime.utcnow())
        entry = ScheduledJob(
            schedule_id=str(uuid.uuid4())[:8],
            tema=tema,
            pipeline=pipeline,
            config=config or {},
            run_at=next_run,
            cron=expression,
            priority=priority,
            max_retries=max_retries,
            retry_backoff_seconds=retry_backoff_seconds,
        )
        self._register(entry)
        logger.debug(
            f"Scheduler: {entry.schedule_id} cron '{expression}' "
            f"próxima ejecución {next_run.isoformat()}"
        )
        return entry

    def cancel(self, schedule_id: str) -> bool:
        """Cancela una programación. Retorna False si no existe o ya cancelada."""
        entry = self._scheduled.get(schedule_id)
        if entry is None or entry.cancelled:
            return False
        entry.cancelled = True
        self._awaiting.pop(schedule_id, None)
        logger.info(f"Scheduler: {schedule_id} cancelado")
        return True

    def get(self, schedule_id: str) -> Optional[ScheduledJob]:
        return self._scheduled.get(schedule_id)

    def list_scheduled(self, include_cancelled: bool = False) -> List[ScheduledJob]:
        """Lista programaciones. Por defecto excluye canceladas y one-shots ya completados."""
        entries = list(self._scheduled.values())
        if not include_cancelled:
            entries = [e for e in entries if not e.cancelled and not e.completed]
        entries.sort(key=lambda e: e.run_at)
        return entries

    # ============================================
    # Internal
    # ============================================
    def _register(self, entry: ScheduledJob) -> None:
        self._scheduled[entry.schedule_id] = entry
        heapq.heappush(self._heap, (_epoch_utc(entry.run_at), entry.schedule_id))

    async def _loop(self) -> None:
        while self._running:
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # nunca matar el loop por un entry corrupto
                logger.error(f"Scheduler loop error: {e}")
            await asyncio.sleep(self._poll_seconds)

    async def _tick(self) -> None:
        """Procesa retries pendientes y entries cuyo run_at ya pasó."""
        self._check_awaiting()

        now = time.time()
        while self._heap and self._heap[0][0] <= now:
            _, schedule_id = heapq.heappop(self._heap)
            entry = self._scheduled.get(schedule_id)
            if entry is None or entry.cancelled or entry.completed:
                continue
            await self._fire(entry)

    def _check_awaiting(self) -> None:
        """Revisa jobs en vuelo: éxito -> siguiente run; fallo -> retry/backoff."""
        for schedule_id, job_id in list(self._awaiting.items()):
            entry = self._scheduled.get(schedule_id)
            job = self._pool.get(job_id)

            if entry is None or job is None:
                self._awaiting.pop(schedule_id, None)
                continue

            if job.status in (JobStatus.PENDING, JobStatus.RUNNING):
                continue

            self._awaiting.pop(schedule_id, None)

            if job.status == JobStatus.COMPLETED:
                self._schedule_next(entry)
                continue

            # FAILED o CANCELLED
            if job.status == JobStatus.FAILED and entry.attempts < entry.max_retries:
                entry.attempts += 1
                delay = entry.retry_backoff_seconds * (2 ** (entry.attempts - 1))
                entry.run_at = datetime.utcnow() + timedelta(seconds=delay)
                heapq.heappush(self._heap, (_epoch_utc(entry.run_at), entry.schedule_id))
                logger.warning(
                    f"Scheduler: {entry.schedule_id} falló, retry "
                    f"{entry.attempts}/{entry.max_retries} en {delay}s"
                )
                continue

            # Fallo final (sin retries restantes) o job cancelado
            if entry.recurring:
                # Un fallo no detiene una recurrencia; se reprograma el siguiente run
                self._schedule_next(entry)
            else:
                entry.completed = True
                logger.warning(f"Scheduler: {entry.schedule_id} one-shot falló definitivamente")

    def _schedule_next(self, entry: ScheduledJob) -> None:
        """Reprograma el siguiente run tras completarse el actual (sin solapamiento)."""
        if entry.cancelled:
            return

        if entry.cron:
            entry.run_at = next_cron_time(entry.cron, datetime.utcnow())
            heapq.heappush(self._heap, (_epoch_utc(entry.run_at), entry.schedule_id))
        elif entry.interval_seconds:
            entry.run_at = datetime.utcnow() + timedelta(seconds=entry.interval_seconds)
            heapq.heappush(self._heap, (_epoch_utc(entry.run_at), entry.schedule_id))
        else:
            entry.completed = True  # one-shot completado con éxito

    async def _fire(self, entry: ScheduledJob) -> None:
        try:
            job = await self._pool.submit(
                entry.tema, entry.pipeline, entry.config, priority=entry.priority
            )
            entry.last_job_id = job.job_id
            entry.runs += 1
            self._awaiting[entry.schedule_id] = job.job_id
            logger.info(
                f"Scheduler: {entry.schedule_id} disparado -> job {job.job_id} "
                f"(run #{entry.runs})"
            )
        except Exception as e:
            logger.error(f"Scheduler: error lanzando {entry.schedule_id}: {e}")
            if entry.max_retries and entry.attempts < entry.max_retries:
                entry.attempts += 1
                delay = entry.retry_backoff_seconds * (2 ** (entry.attempts - 1))
                entry.run_at = datetime.utcnow() + timedelta(seconds=delay)
                heapq.heappush(self._heap, (_epoch_utc(entry.run_at), entry.schedule_id))
            elif not entry.recurring:
                entry.completed = True


# ============================================
# Instancia global singleton
# ============================================
crew_scheduler = CrewScheduler()
