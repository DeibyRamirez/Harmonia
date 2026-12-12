"""Router inteligente de modelos - Selecciona el mejor modelo según la tarea.

Principio: Separación de responsabilidades - Los agentes no deciden qué modelo usan,
el router lo decide basándose en el tipo de tarea, complejidad y recursos disponibles.
"""
from enum import Enum
from typing import Literal, Optional
from dataclasses import dataclass
from src.config.llms import LLMConfig, ModelKey
from src.config.settings import settings


class TaskComplexity(str, Enum):
    """Niveles de complejidad de tarea."""
    SIMPLE = "simple"      # Clasificación, extracción, formateo
    MODERATE = "moderate"  # Análisis, síntesis, planificación
    COMPLEX = "complex"    # Razonamiento profundo, arquitectura, debugging
    CODING = "coding"      # Generación/revisión de código


class TaskType(str, Enum):
    """Tipos de tarea para routing especializado."""
    RESEARCH = "research"
    WRITING = "writing"
    CODING = "coding"
    REVIEW = "review"
    PLANNING = "planning"
    EXTRACTION = "extraction"
    CLASSIFICATION = "classification"
    SUMMARIZATION = "summarization"


@dataclass(frozen=True)
class ModelRoute:
    """Resultado del routing: qué modelo usar y por qué."""
    model_key: ModelKey
    reason: str
    estimated_tokens: int
    max_timeout: int


class ModelRouter:
    """Router inteligente - Single Responsibility: decide qué modelo usar."""

    # Mapeo de tipo de tarea -> modelo preferido
    _TASK_TYPE_MAP: dict[TaskType, ModelKey] = {
        TaskType.RESEARCH: "reasoning",
        TaskType.WRITING: "reasoning",
        TaskType.CODING: "code",
        TaskType.REVIEW: "code",
        TaskType.PLANNING: "reasoning",
        TaskType.EXTRACTION: "fast",
        TaskType.CLASSIFICATION: "fast",
        TaskType.SUMMARIZATION: "fast",
    }

    # Mapeo de complejidad -> modelo (override si es más complejo)
    _COMPLEXITY_MAP: dict[TaskComplexity, ModelKey] = {
        TaskComplexity.SIMPLE: "fast",
        TaskComplexity.MODERATE: "reasoning",
        TaskComplexity.COMPLEX: "reasoning",
        TaskComplexity.CODING: "code",
    }

    # Estimación de tokens por tipo de tarea
    _TOKEN_ESTIMATES: dict[TaskType, int] = {
        TaskType.RESEARCH: 3000,
        TaskType.WRITING: 4000,
        TaskType.CODING: 6000,
        TaskType.REVIEW: 5000,
        TaskType.PLANNING: 2000,
        TaskType.EXTRACTION: 1000,
        TaskType.CLASSIFICATION: 500,
        TaskType.SUMMARIZATION: 1500,
    }

    def __init__(self):
        self._override: dict[str, ModelKey] = {}  # Overrides manuales por agente

    def set_override(self, agent_name: str, model_key: ModelKey) -> None:
        """Fuerza un modelo específico para un agente (configuración explícita)."""
        self._override[agent_name] = model_key

    def clear_override(self, agent_name: str) -> None:
        """Elimina override manual."""
        self._override.pop(agent_name, None)

    def route(
        self,
        task_type: TaskType,
        complexity: TaskComplexity = TaskComplexity.MODERATE,
        agent_name: Optional[str] = None,
    ) -> ModelRoute:
        """Determina el mejor modelo para la tarea dada.

        Prioridad:
        1. Override manual por agente
        2. Tipo de tarea (especialización)
        3. Complejidad (recursos necesarios)
        """
        # 1. Override manual tiene prioridad máxima
        if agent_name and agent_name in self._override:
            model_key = self._override[agent_name]
            return ModelRoute(
                model_key=model_key,
                reason=f"Override manual para agente '{agent_name}'",
                estimated_tokens=self._TOKEN_ESTIMATES.get(task_type, 2000),
                max_timeout=self._get_timeout(model_key),
            )

        # 2. Tipo de tarea (especialización: coding -> code model)
        model_key = self._TASK_TYPE_MAP.get(task_type, "reasoning")

        # 3. Complejidad puede hacer upgrade (simple -> fast, complex -> reasoning)
        complexity_model = self._COMPLEXITY_MAP[complexity]
        if self._is_upgrade(model_key, complexity_model):
            model_key = complexity_model

        return ModelRoute(
            model_key=model_key,
            reason=f"Task: {task_type.value}, Complexity: {complexity.value}",
            estimated_tokens=self._TOKEN_ESTIMATES.get(task_type, 2000),
            max_timeout=self._get_timeout(model_key),
        )

    def _is_upgrade(self, current: ModelKey, proposed: ModelKey) -> bool:
        """Verifica si proposed es un 'upgrade' sobre current."""
        hierarchy = {"fast": 0, "reasoning": 1, "code": 2}
        return hierarchy.get(proposed, 0) > hierarchy.get(current, 0)

    def _get_timeout(self, model_key: ModelKey) -> int:
        """Retorna timeout configurado para el modelo."""
        timeouts = {
            "fast": settings.ollama_timeout_fast,
            "reasoning": settings.ollama_timeout_reasoning,
            "code": settings.ollama_timeout_code,
            "embedding": settings.ollama_timeout_fast,
        }
        return timeouts.get(model_key, 120)

    def get_llm(self, route: ModelRoute):
        """Obtiene la instancia LLM para una ruta dada."""
        return LLMConfig.get_llm(route.model_key)

    def get_llm_for_agent(
        self,
        agent_name: str,
        task_type: TaskType = TaskType.RESEARCH,
        complexity: TaskComplexity = TaskComplexity.MODERATE,
    ):
        """Convenience: obtiene LLM directamente para un agente."""
        route = self.route(task_type, complexity, agent_name)
        return self.get_llm(route)


# Instancia global singleton
model_router = ModelRouter()


# ============================================
# Helpers para uso directo en factories
# ============================================
def get_llm_for_task(
    task_type: TaskType,
    complexity: TaskComplexity = TaskComplexity.MODERATE,
    agent_name: Optional[str] = None,
):
    """Helper directo: from src.config.model_router import get_llm_for_task"""
    return model_router.get_llm_for_agent(agent_name or "unknown", task_type, complexity)


def route_for_agent(agent_name: str, task_type: TaskType) -> ModelRoute:
    """Helper para obtener ruta completa con metadata."""
    return model_router.route(task_type, agent_name=agent_name)