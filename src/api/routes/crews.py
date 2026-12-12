"""API Routes - Crews management."""
import asyncio
from typing import Dict, Any, Optional, List
from fastapi import APIRouter, HTTPException, BackgroundTasks, Query
from pydantic import BaseModel, Field

from src.crews.flujo_principal import (
    ejecutar_flujo,
    ejecutar_flujo_async,
    list_flows,
    get_flow,
    validate_pipeline_config,
)
from src.crews.crew_builder import (
    build_crew_from_config,
    list_crew_presets,
    get_crew_preset,
    CREW_PRESETS,
)
from src.core.persistence import persistence, get_execution
from src.core.message_bus import message_bus, Topics

router = APIRouter(prefix="/crews", tags=["crews"])


# ============================================
# Request/Response Models
# ============================================
class CrewRunRequest(BaseModel):
    tema: str = Field(..., min_length=1, max_length=500, description="Tema u objetivo del crew")
    pipeline: str = Field(default="standard", description="Pipeline a ejecutar")
    config: Optional[Dict[str, Any]] = Field(default=None, description="Configuración adicional")


class CrewRunResponse(BaseModel):
    crew_id: str
    tema: str
    pipeline: str
    status: str
    resultado: Optional[str] = None
    metrics: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


class CrewPresetResponse(BaseModel):
    name: str
    agents: int
    tasks: int
    description: str


class CrewListResponse(BaseModel):
    crews: List[Dict[str, Any]]
    total: int


# ============================================
# Endpoints
# ============================================
@router.post("/run", response_model=CrewRunResponse)
async def run_crew(request: CrewRunRequest, background_tasks: BackgroundTasks):
    """Ejecuta un crew completo de forma asíncrona."""
    try:
        # Validar pipeline (built-in o custom_agent)
        validate_pipeline_config(request.pipeline, request.config)

        # Ejecutar en threadpool (CrewAI es bloqueante; NO debe correr en el loop)
        result = await asyncio.to_thread(
            ejecutar_flujo,
            tema=request.tema,
            pipeline=request.pipeline,
            config=request.config,
        )

        return CrewRunResponse(**result)

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"Error ejecutando crew: {str(e)}")


@router.post("/run/sync", response_model=CrewRunResponse)
def run_crew_sync(request: CrewRunRequest):
    """Ejecuta crew de forma síncrona (blocking) - para testing."""
    try:
        validate_pipeline_config(request.pipeline, request.config)

        result = ejecutar_flujo(
            tema=request.tema,
            pipeline=request.pipeline,
            config=request.config,
        )
        return CrewRunResponse(**result)

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"Error ejecutando crew: {str(e)}")


@router.get("/presets", response_model=Dict[str, CrewPresetResponse])
def list_presets():
    """Lista presets de crews disponibles."""
    presets = list_crew_presets()
    return {
        name: CrewPresetResponse(name=name, **data)
        for name, data in presets.items()
    }


@router.get("/presets/{preset_name}")
def get_preset(preset_name: str):
    """Obtiene detalles de un preset específico."""
    if preset_name not in CREW_PRESETS:
        raise HTTPException(404, f"Preset '{preset_name}' no encontrado")
    return list_crew_presets()[preset_name]


@router.post("/custom", response_model=CrewRunResponse)
async def run_custom_crew(config: Dict[str, Any], background_tasks: BackgroundTasks):
    """Ejecuta crew construido desde configuración personalizada (JSON)."""
    try:
        tema = config.get("tema", "{tema}")

        def _run_custom() -> Any:
            crew = build_crew_from_config(config)
            return crew.kickoff(inputs={"tema": tema})

        # CrewAI es bloqueante -> threadpool, sin congelar el event loop
        resultado = await asyncio.to_thread(_run_custom)

        return CrewRunResponse(
            crew_id="custom",
            tema=tema,
            pipeline="custom",
            status="completed",
            resultado=str(resultado),
        )

    except Exception as e:
        raise HTTPException(500, f"Error en crew personalizado: {str(e)}")


@router.get("/flows")
def list_flows():
    """Lista flows disponibles (CrewAI Flows)."""
    return list_flows()


@router.get("/executions", response_model=CrewListResponse)
async def list_executions(
    status: Optional[str] = Query(None, description="Filtrar por estado"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Lista ejecuciones históricas."""
    executions = await persistence.list_crew_executions(status=status, limit=limit, offset=offset)

    return CrewListResponse(
        crews=[
            {
                "crew_id": e.crew_id,
                "tema": e.tema,
                "status": e.status,
                "started_at": e.started_at.isoformat() if e.started_at else None,
                "completed_at": e.completed_at.isoformat() if e.completed_at else None,
                "duration_seconds": e.duration_seconds,
            }
            for e in executions
        ],
        total=len(executions),
    )


@router.get("/executions/{crew_id}")
async def get_execution_detail(crew_id: str):
    """Obtiene detalle completo de una ejecución."""
    row = await persistence.get_crew_execution(crew_id)
    if row is None or row.deleted_at is not None:
        raise HTTPException(404, f"Ejecución '{crew_id}' no encontrada")
    execution = await get_execution(crew_id)
    if not execution:
        raise HTTPException(404, f"Ejecución '{crew_id}' no encontrada")
    return execution


@router.delete("/executions/{crew_id}")
async def delete_execution(crew_id: str):
    """Soft delete de una ejecución del historial (recuperable en BD)."""
    deleted = await persistence.delete_crew_execution(crew_id)
    if not deleted:
        raise HTTPException(404, f"Ejecución '{crew_id}' no encontrada")
    return {"crew_id": crew_id, "status": "deleted"}


# ============================================
# WebSocket para progreso en tiempo real
# ============================================
# Se define en websocket.py