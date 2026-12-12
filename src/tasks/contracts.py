"""Contratos tipados para Tareas - Validación Pydantic, serialización, documentación.

Principios:
- Single Responsibility: Solo define contratos, no lógica de ejecución
- Interface Segregation: Especs separadas para Task, Context, Pipeline
- Open/Closed: Extensible con nuevos campos sin romper existentes
"""
from typing import Any, Dict, List, Optional, Set, Literal, Union
from pydantic import BaseModel, Field, field_validator
from datetime import datetime
from enum import Enum


class TaskStatus(str, Enum):
    """Estados de una tarea."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class TaskPriority(str, Enum):
    """Prioridad de ejecución."""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class OutputFormat(str, Enum):
    """Formatos de salida esperados."""
    MARKDOWN = "markdown"
    JSON = "json"
    YAML = "yaml"
    PYTHON = "python"
    TEXT = "text"
    MERMAID = "mermaid"
    OPENAPI = "openapi"


# ============================================
# TaskSpec - Contrato completo de una tarea
# ============================================
class TaskSpec(BaseModel):
    """Especificación completa e inmutable de una tarea.

    Ventajas sobre dict/args sueltos:
    - Validación automática de tipos y constraints
    - Documentación viva (schema JSON generable)
    - Serialización/deserialización segura
    - Composable: se puede construir programáticamente
    """
    # Identidad
    name: str = Field(..., min_length=1, max_length=100, description="Identificador único de la tarea")
    description: str = Field(..., min_length=10, description="Descripción detallada de qué hacer")
    expected_output: str = Field(..., min_length=10, description="Formato y contenido esperado del output")

    # Asignación
    agent_role: str = Field(..., description="Rol del agente responsable (debe coincidir con Agent.role)")
    agent_name: Optional[str] = Field(None, description="Nombre específico del agente (opcional)")

    # Dependencias y flujo
    context_tasks: List[str] = Field(default_factory=list, description="Nombres de tareas previas de las que depende")
    depends_on: List[str] = Field(default_factory=list, description="Alias para context_tasks (compatibilidad)")

    # Configuración de ejecución
    priority: TaskPriority = Field(default=TaskPriority.NORMAL)
    max_retries: int = Field(default=0, ge=0, le=5)
    timeout_seconds: int = Field(default=300, ge=30, le=3600)
    async_execution: bool = Field(default=False, description="Si True, se ejecuta en paralelo si no hay deps")

    # Output
    output_format: OutputFormat = Field(default=OutputFormat.MARKDOWN)
    output_file: Optional[str] = Field(None, description="Ruta relativa para guardar output (ej: outputs/resultado.md)")
    output_schema: Optional[Dict[str, Any]] = Field(None, description="Schema JSON para validar output estructurado")

    # Variables de plantilla (se reemplazan en runtime)
    template_vars: Dict[str, str] = Field(default_factory=dict, description="Variables para interpolación en description/expected_output")

    # Metadatos
    tags: Set[str] = Field(default_factory=set)
    version: str = Field(default="1.0.0")
    created_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    # Configuración avanzada
    allow_delegation: bool = Field(default=False)
    max_iter: Optional[int] = Field(default=None, ge=1, le=20)
    tools: List[str] = Field(default_factory=list, description="Nombres de tools requeridas (para validación)")

    @field_validator("context_tasks", "depends_on", mode="before")
    @classmethod
    def _merge_context(cls, v):
        """Merge context_tasks y depends_on para compatibilidad."""
        return v

    def model_post_init(self, __context):
        """Post-inicialización: merge depends_on -> context_tasks."""
        if self.depends_on and not self.context_tasks:
            self.context_tasks = self.depends_on.copy()

    def interpolate(self, variables: Dict[str, str]) -> "TaskSpec":
        """Crea nueva TaskSpec con variables interpoladas en description y expected_output."""
        new_vars = {**self.template_vars, **variables}

        def interpolate(text: str) -> str:
            for k, v in new_vars.items():
                text = text.replace(f"{{{k}}}", v)
            return text

        return self.model_copy(update={
            "description": interpolate(self.description),
            "expected_output": interpolate(self.expected_output),
            "template_vars": new_vars,
        })

    def to_crewai_kwargs(self, agent) -> Dict[str, Any]:
        """Convierte a kwargs para crewai.Task constructor."""
        return {
            "description": self.description,
            "expected_output": self.expected_output,
            "agent": agent,
            "context": [],  # Se resuelve en runtime por nombre
            "async_execution": self.async_execution,
            "output_file": self.output_file,
        }


# ============================================
# TaskContext - Contexto de ejecución runtime
# ============================================
class TaskContext(BaseModel):
    """Contexto de ejecución de una tarea (runtime, mutable)."""
    task_name: str
    crew_id: str
    execution_id: str

    # Inputs resueltos
    inputs: Dict[str, Any] = Field(default_factory=dict)
    context_outputs: Dict[str, Any] = Field(default_factory=dict)  # Outputs de tareas previas

    # Estado
    status: TaskStatus = TaskStatus.PENDING
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error: Optional[str] = None
    retry_count: int = 0

    # Métricas
    tokens_used: int = 0
    duration_seconds: float = 0.0
    tools_called: List[str] = Field(default_factory=list)

    # Output final
    raw_output: Optional[str] = None
    parsed_output: Optional[Any] = None

    def mark_started(self) -> None:
        self.status = TaskStatus.RUNNING
        self.started_at = datetime.utcnow()

    def mark_completed(self, output: str, parsed: Any = None, tokens: int = 0) -> None:
        self.status = TaskStatus.COMPLETED
        self.completed_at = datetime.utcnow()
        self.raw_output = output
        self.parsed_output = parsed
        self.tokens_used = tokens
        if self.started_at:
            self.duration_seconds = (self.completed_at - self.started_at).total_seconds()

    def mark_failed(self, error: str) -> None:
        self.status = TaskStatus.FAILED
        self.completed_at = datetime.utcnow()
        self.error = error
        if self.started_at:
            self.duration_seconds = (self.completed_at - self.started_at).total_seconds()


# ============================================
# PipelineSpec - Definición de pipeline completo
# ============================================
class PipelineSpec(BaseModel):
    """Especificación de un pipeline completo (secuencia de tareas)."""
    name: str = Field(..., min_length=1, max_length=100)
    description: str = Field(default="")
    version: str = Field(default="1.0.0")

    # Tareas en orden de ejecución
    tasks: List[TaskSpec] = Field(..., min_length=1)

    # Configuración global
    default_agent_model: str = Field(default="reasoning")
    max_parallel_tasks: int = Field(default=1, ge=1, le=10)
    fail_fast: bool = Field(default=True)
    memory_enabled: bool = Field(default=True)

    # Metadatos
    tags: Set[str] = Field(default_factory=set)
    author: str = Field(default="")
    created_at: datetime = Field(default_factory=datetime.utcnow)

    @field_validator("tasks")
    @classmethod
    def _validate_task_names_unique(cls, v):
        names = [t.name for t in v]
        if len(names) != len(set(names)):
            raise ValueError("Task names must be unique within pipeline")
        return v

    def get_task(self, name: str) -> Optional[TaskSpec]:
        """Obtiene tarea por nombre."""
        for t in self.tasks:
            if t.name == name:
                return t
        return None

    def get_execution_order(self) -> List[List[str]]:
        """Calcula orden de ejecución (niveles paralelos) basado en dependencias.
        Retorna lista de listas: cada sublista son tareas que pueden correr en paralelo.
        """
        # Kahn's algorithm para topological sort con niveles
        from collections import defaultdict, deque

        # Build graph
        graph = {t.name: set(t.context_tasks) for t in self.tasks}
        reverse_graph = defaultdict(set)
        for t in self.tasks:
            for dep in t.context_tasks:
                reverse_graph[dep].add(t.name)

        # Initialize
        in_degree = {name: len(deps) for name, deps in graph.items()}
        queue = deque([name for name, deg in in_degree.items() if deg == 0])
        levels = []

        while queue:
            level_size = len(queue)
            current_level = []
            for _ in range(level_size):
                name = queue.popleft()
                current_level.append(name)
                for dependent in reverse_graph[name]:
                    in_degree[dependent] -= 1
                    if in_degree[dependent] == 0:
                        queue.append(dependent)
            levels.append(current_level)

        # Check for cycles
        if sum(len(l) for l in levels) != len(self.tasks):
            raise ValueError("Circular dependency detected in pipeline tasks")

        return levels

    def to_crewai_flow(self) -> Dict[str, Any]:
        """Convierte a configuración para CrewAI Flow."""
        return {
            "pipeline_name": self.name,
            "tasks": [t.model_dump() for t in self.tasks],
            "execution_order": self.get_execution_order(),
            "config": {
                "default_agent_model": self.default_agent_model,
                "max_parallel_tasks": self.max_parallel_tasks,
                "fail_fast": self.fail_fast,
                "memory_enabled": self.memory_enabled,
            }
        }


# ============================================
# Predefined Pipeline Specs (como código, no hardcoded en factory)
# ============================================
PIPELINE_SPECS: Dict[str, PipelineSpec] = {}

def register_pipeline(spec: PipelineSpec) -> None:
    """Registra un PipelineSpec globalmente."""
    PIPELINE_SPECS[spec.name] = spec

def get_pipeline_spec(name: str) -> Optional[PipelineSpec]:
    """Obtiene PipelineSpec por nombre."""
    return PIPELINE_SPECS.get(name)

def list_pipeline_specs() -> Dict[str, PipelineSpec]:
    """Lista todos los PipelineSpecs registrados."""
    return PIPELINE_SPECS.copy()