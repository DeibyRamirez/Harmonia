"""API Routes - Scheduler de crews (one-shot y recurrente)."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.core.scheduler import crew_scheduler
from src.tasks.fabrica_tareas import PIPELINES


router = APIRouter(prefix="/schedules", tags=["schedules"])


# ============================================
# Models
# ============================================
class ScheduleCreateRequest(BaseModel):
    tema: str = Field(..., min_length=1, max_length=500)
    pipeline: str = Field(default="standard")
    config: Optional[Dict[str, Any]] = None
    delay_seconds: Optional[float] = Field(
        default=None, ge=1, description="Ejecutar dentro de N segundos"
    )
    run_at: Optional[datetime] = Field(
        default=None, description="Ejecutar en fecha/hora UTC (ISO 8601)"
    )
    interval_seconds: Optional[int] = Field(
        default=None,
        ge=5,
        description="Repetir cada N segundos (opcional; convierte en recurrente)",
    )
    cron: Optional[str] = Field(
        default=None,
        description='Expresión cron 5 campos UTC, ej: "0 9 * * 1-5" (0=Domingo)',
    )
    priority: int = Field(default=0, ge=-100, le=100)
    max_retries: int = Field(default=0, ge=0, le=10, description="Reintentos ante fallo")
    retry_backoff_seconds: int = Field(
        default=60, ge=5, le=3600, description="Backoff base (exponencial: n, 2n, 4n...)"
    )


class ScheduleResponse(BaseModel):
    schedule_id: str
    tema: str
    pipeline: str
    run_at: str
    interval_seconds: Optional[int] = None
    cron: Optional[str] = None
    priority: int = 0
    max_retries: int = 0
    retry_backoff_seconds: int = 60
    last_job_id: Optional[str] = None
    runs: int
    attempts: int = 0
    cancelled: bool
    completed: bool = False
    created_at: str


def _to_response(entry) -> ScheduleResponse:
    return ScheduleResponse(**entry.to_dict())


# ============================================
# Endpoints
# ============================================
@router.post("", response_model=ScheduleResponse, status_code=201)
async def create_schedule(request: ScheduleCreateRequest):
    """Programa una ejecución: `cron` O (`delay_seconds`/`run_at`).

    Opcional en todos los modos: `interval_seconds`, `priority`,
    `max_retries` y `retry_backoff_seconds`.
    """
    if request.pipeline not in PIPELINES:
        raise HTTPException(
            400,
            f"Pipeline '{request.pipeline}' no existe. Disponibles: {list(PIPELINES.keys())}",
        )

    if request.cron:
        if request.delay_seconds is not None or request.run_at is not None:
            raise HTTPException(400, "Usa 'cron' O 'delay_seconds'/'run_at', no ambos")

    if not request.cron and request.delay_seconds is None and request.run_at is None:
        raise HTTPException(400, "Debes indicar cron o delay_seconds/run_at")

    if request.cron and request.interval_seconds is not None:
        raise HTTPException(400, "Usa 'cron' O 'interval_seconds', no ambos")

    if not crew_scheduler.running:
        raise HTTPException(503, "Scheduler no está activo (arranca la API con SCHEDULER_ENABLED=true)")

    if request.cron:
        try:
            entry = crew_scheduler.schedule_cron(
                request.cron,
                request.tema,
                request.pipeline,
                request.config,
                priority=request.priority,
                max_retries=request.max_retries,
                retry_backoff_seconds=request.retry_backoff_seconds,
            )
        except ValueError as e:
            raise HTTPException(400, f"Cron inválido: {e}")
    elif request.delay_seconds is not None:
        entry = crew_scheduler.schedule_in(
            request.delay_seconds,
            request.tema,
            request.pipeline,
            request.config,
            request.interval_seconds,
            priority=request.priority,
            max_retries=request.max_retries,
            retry_backoff_seconds=request.retry_backoff_seconds,
        )
    else:
        assert request.run_at is not None
        run_at = request.run_at
        # Normalizar a UTC naive (el scheduler compara en UTC)
        if run_at.tzinfo is not None:
            run_at = run_at.astimezone(timezone.utc).replace(tzinfo=None)
        entry = crew_scheduler.schedule_at(
            run_at,
            request.tema,
            request.pipeline,
            request.config,
            request.interval_seconds,
            priority=request.priority,
            max_retries=request.max_retries,
            retry_backoff_seconds=request.retry_backoff_seconds,
        )

    return _to_response(entry)


@router.get("", response_model=List[ScheduleResponse])
async def list_schedules(include_cancelled: bool = False):
    """Lista programaciones activas (o todas si include_cancelled=true)."""
    return [_to_response(e) for e in crew_scheduler.list_scheduled(include_cancelled)]


@router.get("/{schedule_id}", response_model=ScheduleResponse)
async def get_schedule(schedule_id: str):
    """Detalle de una programación."""
    entry = crew_scheduler.get(schedule_id)
    if entry is None:
        raise HTTPException(404, f"Schedule no encontrado: {schedule_id}")
    return _to_response(entry)


@router.delete("/{schedule_id}")
async def cancel_schedule(schedule_id: str):
    """Cancela una programación."""
    if not crew_scheduler.cancel(schedule_id):
        raise HTTPException(409, f"Schedule no cancelable o inexistente: {schedule_id}")
    return {"schedule_id": schedule_id, "status": "cancelled"}
