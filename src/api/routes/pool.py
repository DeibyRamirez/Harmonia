"""API Routes - Crew Pool (concurrencia controlada)."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from src.core.crew_pool import JobStatus, crew_pool


router = APIRouter(prefix="/pool", tags=["pool"])


# ============================================
# Models
# ============================================
class PoolSubmitRequest(BaseModel):
    tema: str = Field(..., min_length=1, max_length=500, description="Tema u objetivo del crew")
    pipeline: str = Field(default="standard", description="Pipeline a ejecutar")
    config: Optional[Dict[str, Any]] = Field(default=None, description="Configuración adicional")
    priority: int = Field(
        default=0,
        ge=-100,
        le=100,
        description="Mayor número = se ejecuta antes en la cola",
    )


class PoolJobResponse(BaseModel):
    job_id: str
    tema: str
    pipeline: str
    priority: int = 0
    status: str
    error: Optional[str] = None
    created_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    duration_seconds: Optional[float] = None
    result: Optional[Dict[str, Any]] = None


class PoolStatsResponse(BaseModel):
    max_concurrent: int
    total_jobs: int
    queue_size: int = 0
    by_status: Dict[str, int]


# ============================================
# Endpoints
# ============================================
@router.post("/submit", response_model=PoolJobResponse, status_code=202)
async def submit_job(request: PoolSubmitRequest):
    """Encola un crew en el pool y retorna el job (no espera ejecución)."""
    from src.crews.flujo_principal import validate_pipeline_config

    try:
        validate_pipeline_config(request.pipeline, request.config)
    except ValueError as e:
        raise HTTPException(400, str(e))

    job = await crew_pool.submit(
        request.tema, request.pipeline, request.config, priority=request.priority
    )
    return PoolJobResponse(**job.to_dict())


@router.get("/jobs", response_model=List[PoolJobResponse])
async def list_jobs(
    status: Optional[str] = Query(default=None, description="Filtrar por estado"),
    limit: int = Query(default=50, ge=1, le=200),
):
    """Lista jobs del pool (más recientes primero)."""
    status_filter = None
    if status:
        try:
            status_filter = JobStatus(status)
        except ValueError:
            raise HTTPException(400, f"Estado inválido: {status}")

    jobs = crew_pool.list_jobs(status=status_filter, limit=limit)
    return [PoolJobResponse(**j.to_dict()) for j in jobs]


@router.get("/jobs/{job_id}", response_model=PoolJobResponse)
async def get_job(job_id: str):
    """Obtiene estado/resultado de un job."""
    job = crew_pool.get(job_id)
    if job is None:
        raise HTTPException(404, f"Job no encontrado: {job_id}")
    return PoolJobResponse(**job.to_dict())


@router.post("/jobs/{job_id}/wait", response_model=PoolJobResponse)
async def wait_job(job_id: str, timeout: float = Query(default=3600, ge=1, le=7200)):
    """Espera (long-poll) a que el job termine y retorna su resultado final."""
    if crew_pool.get(job_id) is None:
        raise HTTPException(404, f"Job no encontrado: {job_id}")
    job = await crew_pool.wait(job_id, timeout=timeout)
    return PoolJobResponse(**job.to_dict())


@router.delete("/jobs/{job_id}")
async def cancel_job(job_id: str):
    """Cancela un job pendiente/en ejecución (best-effort)."""
    if not crew_pool.cancel(job_id):
        raise HTTPException(409, f"Job no cancelable o inexistente: {job_id}")
    return {"job_id": job_id, "status": "cancelled"}


@router.get("/stats", response_model=PoolStatsResponse)
async def pool_stats():
    """Estadísticas del pool."""
    return PoolStatsResponse(**crew_pool.stats())
