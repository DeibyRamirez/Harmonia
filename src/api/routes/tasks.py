"""API Routes - Tasks management."""
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from src.tasks.fabrica_tareas import (
    PIPELINES, list_pipelines, get_pipeline, register_pipeline_steps as register_pipeline,
    _TASK_SPECS,
)
from src.tasks.contracts import (
    TaskSpec, PipelineSpec, TaskStatus, TaskPriority, OutputFormat,
    PIPELINE_SPECS, get_pipeline_spec, list_pipeline_specs, register_pipeline as register_pipeline_spec,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


# ============================================
# Request/Response Models
# ============================================
class TaskSpecResponse(BaseModel):
    name: str
    description: str
    expected_output: str
    agent_role: str
    agent_name: Optional[str] = None
    context_tasks: List[str] = []
    priority: str = "normal"
    timeout_seconds: int = 300
    output_format: str = "markdown"
    output_file: Optional[str] = None
    tags: List[str] = []


class PipelineInfoResponse(BaseModel):
    name: str
    steps: int
    agents: List[str]
    tasks: List[str]


class PipelineSpecResponse(BaseModel):
    name: str
    description: str
    version: str
    tasks: List[TaskSpecResponse]
    default_agent_model: str
    max_parallel_tasks: int
    fail_fast: bool
    memory_enabled: bool
    tags: List[str]


# ============================================
# Endpoints
# ============================================
@router.get("/specs", response_model=Dict[str, TaskSpecResponse])
def list_task_specs():
    """Lista todas las especificaciones de tareas base."""
    return {
        key: TaskSpecResponse(
            name=spec.name,
            description=spec.description,
            expected_output=spec.expected_output,
            agent_role=spec.agent_role,
            agent_name=spec.agent_name,
            context_tasks=spec.context_tasks,
            priority=spec.priority.value,
            timeout_seconds=spec.timeout_seconds,
            output_format=spec.output_format.value,
            output_file=spec.output_file,
            tags=list(spec.tags),
        )
        for key, spec in _TASK_SPECS.items()
    }


@router.get("/specs/{spec_name}")
def get_task_spec(spec_name: str):
    """Obtiene especificación de tarea por nombre."""
    if spec_name not in _TASK_SPECS:
        raise HTTPException(404, f"Task spec '{spec_name}' no encontrada")
    spec = _TASK_SPECS[spec_name]
    return TaskSpecResponse(
        name=spec.name,
        description=spec.description,
        expected_output=spec.expected_output,
        agent_role=spec.agent_role,
        agent_name=spec.agent_name,
        context_tasks=spec.context_tasks,
        priority=spec.priority.value,
        timeout_seconds=spec.timeout_seconds,
        output_format=spec.output_format.value,
        output_file=spec.output_file,
        tags=list(spec.tags),
    )


@router.get("/pipelines", response_model=Dict[str, PipelineInfoResponse])
def list_pipelines_endpoint():
    """Lista pipelines disponibles."""
    return {
        name: PipelineInfoResponse(name=name, **info)
        for name, info in list_pipelines().items()
    }


@router.get("/pipelines/{pipeline_name}")
def get_pipeline_endpoint(pipeline_name: str):
    """Obtiene detalle de un pipeline."""
    if pipeline_name not in PIPELINES:
        raise HTTPException(404, f"Pipeline '{pipeline_name}' no encontrado")

    steps = PIPELINES[pipeline_name]
    return {
        "name": pipeline_name,
        "steps": len(steps),
        "agents": [step[0] for step in steps],
        "tasks": [step[1].__name__ for step in steps],
        "detail": [
            {"agent": step[0], "task_factory": step[1].__name__}
            for step in steps
        ]
    }


@router.post("/pipelines")
def create_custom_pipeline(pipeline_name: str, steps: List[Dict[str, str]]):
    """Registra un pipeline personalizado.

    steps: [{"agent": "investigador", "task": "tarea_investigar"}, ...]
    """
    try:
        from src.tasks.fabrica_tareas import _TASK_SPECS as SPECS
        from src.agents.fabrica_agentes import AGENT_FACTORIES

        # Validar steps
        pipeline_steps = []
        for step in steps:
            agent_key = step["agent"]
            task_factory_name = step["task"]

            if agent_key not in AGENT_FACTORIES:
                raise HTTPException(400, f"Agente '{agent_key}' no existe")

            # Buscar factory function
            from src.tasks import fabrica_tareas
            if not hasattr(fabrica_tareas, task_factory_name):
                raise HTTPException(400, f"Task factory '{task_factory_name}' no existe")

            factory_func = getattr(fabrica_tareas, task_factory_name)
            pipeline_steps.append((agent_key, factory_func))

        register_pipeline(pipeline_name, pipeline_steps)
        return {"message": f"Pipeline '{pipeline_name}' registrado", "steps": len(pipeline_steps)}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, f"Error registrando pipeline: {str(e)}")


@router.get("/pipeline-specs", response_model=Dict[str, PipelineSpecResponse])
def list_pipeline_specs_endpoint():
    """Lista PipelineSpecs completos (para UI/serialización)."""
    specs = list_pipeline_specs()
    return {
        name: PipelineSpecResponse(
            name=spec.name,
            description=spec.description,
            version=spec.version,
            tasks=[
                TaskSpecResponse(
                    name=t.name,
                    description=t.description,
                    expected_output=t.expected_output,
                    agent_role=t.agent_role,
                    agent_name=t.agent_name,
                    context_tasks=t.context_tasks,
                    priority=t.priority.value,
                    timeout_seconds=t.timeout_seconds,
                    output_format=t.output_format.value,
                    output_file=t.output_file,
                    tags=list(t.tags),
                )
                for t in spec.tasks
            ],
            default_agent_model=spec.default_agent_model,
            max_parallel_tasks=spec.max_parallel_tasks,
            fail_fast=spec.fail_fast,
            memory_enabled=spec.memory_enabled,
            tags=list(spec.tags),
        )
        for name, spec in specs.items()
    }


@router.get("/pipeline-specs/{spec_name}")
def get_pipeline_spec_endpoint(spec_name: str):
    """Obtiene PipelineSpec completo."""
    spec = get_pipeline_spec(spec_name)
    if not spec:
        raise HTTPException(404, f"PipelineSpec '{spec_name}' no encontrado")

    return PipelineSpecResponse(
        name=spec.name,
        description=spec.description,
        version=spec.version,
        tasks=[
            TaskSpecResponse(
                name=t.name,
                description=t.description,
                expected_output=t.expected_output,
                agent_role=t.agent_role,
                agent_name=t.agent_name,
                context_tasks=t.context_tasks,
                priority=t.priority.value,
                timeout_seconds=t.timeout_seconds,
                output_format=t.output_format.value,
                output_file=t.output_file,
                tags=list(t.tags),
            )
            for t in spec.tasks
        ],
        default_agent_model=spec.default_agent_model,
        max_parallel_tasks=spec.max_parallel_tasks,
        fail_fast=spec.fail_fast,
        memory_enabled=spec.memory_enabled,
        tags=list(spec.tags),
    )


@router.get("/enums")
def get_enums():
    """Retorna valores de enums para UI (dropdowns)."""
    return {
        "task_status": [s.value for s in TaskStatus],
        "task_priority": [s.value for s in TaskPriority],
        "output_format": [s.value for s in OutputFormat],
    }