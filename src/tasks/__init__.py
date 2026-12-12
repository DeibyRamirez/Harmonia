"""Tasks package - Factory Pattern para creación de tareas con contratos tipados."""
from src.tasks.contracts import TaskSpec, TaskContext, PipelineSpec
from src.tasks.fabrica_tareas import (
    tarea_investigar,
    tarea_redactar_propuesta,
    tarea_revisar_codigo,
    tarea_planificar,
    tarea_disenar_arquitectura,
    tarea_disenar_tests,
    PIPELINE_STANDARD,
    PIPELINE_FULL,
    PIPELINE_CODE_REVIEW,
    get_pipeline,
    list_pipelines,
)

__all__ = [
    "TaskSpec",
    "TaskContext",
    "PipelineSpec",
    "tarea_investigar",
    "tarea_redactar_propuesta",
    "tarea_revisar_codigo",
    "tarea_planificar",
    "tarea_disenar_arquitectura",
    "tarea_disenar_tests",
    "PIPELINE_STANDARD",
    "PIPELINE_FULL",
    "PIPELINE_CODE_REVIEW",
    "get_pipeline",
    "list_pipelines",
]