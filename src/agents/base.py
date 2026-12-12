"""Clase base y configuración para agentes - Interfaces y contratos.

Principios:
- Interface Segregation: Configuración separada de implementación
- Dependency Inversion: Agentes dependen de abstracciones (LLM interface, Tool interface)
- Open/Closed: Extensible sin modificar código base
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set
from crewai import Agent
from crewai.tools import BaseTool
from src.config.llms import ModelKey
from src.core.exceptions import AgentCreationError


@dataclass(frozen=True)
class AgentConfig:
    """Configuración inmutable para crear un agente.

    Ventajas sobre dict:
    - Type safety
    - Validación en __post_init__
    - Inmutabilidad (thread-safe)
    - Documentación integrada
    """
    role: str
    goal: str
    backstory: str
    model_key: ModelKey = "reasoning"
    tools: List[BaseTool] = field(default_factory=list)
    verbose: bool = True
    allow_delegation: bool = False
    max_iter: int = 5
    max_rpm: int = 10
    memory: bool = True
    cache: bool = True

    # Metadatos para registry/discovery
    name: Optional[str] = None  # Auto-generado desde role si None
    description: str = ""
    tags: Set[str] = field(default_factory=set)
    version: str = "1.0.0"

    def __post_init__(self):
        if not self.role or not self.role.strip():
            raise ValueError("role no puede estar vacío")
        if not self.goal or not self.goal.strip():
            raise ValueError("goal no puede estar vacío")
        if not self.backstory or not self.backstory.strip():
            raise ValueError("backstory no puede estar vacío")
        if self.max_iter < 1:
            raise ValueError("max_iter debe ser >= 1")
        if self.max_rpm < 1:
            raise ValueError("max_rpm debe ser >= 1")

        # Auto-generar name si no proporcionado
        if self.name is None:
            object.__setattr__(self, "name", self.role.lower().replace(" ", "_"))

    def to_crewai_kwargs(self, llm) -> Dict[str, Any]:
        """Convierte a kwargs para crewai.Agent constructor."""
        return {
            "role": self.role,
            "goal": self.goal,
            "backstory": self.backstory,
            "llm": llm,
            "tools": self.tools,
            "verbose": self.verbose,
            "allow_delegation": self.allow_delegation,
            "max_iter": self.max_iter,
            "max_rpm": self.max_rpm,
            "memory": self.memory,
            "cache": self.cache,
        }


class BaseAgent:
    """Clase base abstracta para agentes - Define contrato común.

    No hereda de crewai.Agent directamente (composition over inheritance).
    Proporciona utilidades comunes y valida configuración.
    """

    def __init__(self, config: AgentConfig, llm):
        self.config = config
        self._llm = llm
        self._agent: Optional[Agent] = None
        self._validate_config()

    def _validate_config(self) -> None:
        """Validaciones adicionales post-constructor."""
        if self.config.model_key not in ("fast", "reasoning", "code", "embedding"):
            raise AgentCreationError(
                f"Model key inválido: {self.config.model_key}",
                details={"valid_keys": ["fast", "reasoning", "code", "embedding"]}
            )

    @property
    def agent(self) -> Agent:
        """Lazy initialization del agente CrewAI."""
        if self._agent is None:
            self._agent = Agent(**self.config.to_crewai_kwargs(self._llm))
        return self._agent

    @property
    def name(self) -> str:
        return self.config.name or self.config.role.lower().replace(" ", "_")

    @property
    def role(self) -> str:
        return self.config.role

    def get_tools(self) -> List[BaseTool]:
        """Retorna herramientas asignadas."""
        return self.config.tools

    def add_tool(self, tool: BaseTool) -> None:
        """Añade herramienta (recrea agente si ya inicializado)."""
        if tool not in self.config.tools:
            # Crear nueva config con herramienta añadida (inmutabilidad)
            new_tools = list(self.config.tools) + [tool]
            new_config = AgentConfig(
                role=self.config.role,
                goal=self.config.goal,
                backstory=self.config.backstory,
                model_key=self.config.model_key,
                tools=new_tools,
                verbose=self.config.verbose,
                allow_delegation=self.config.allow_delegation,
                max_iter=self.config.max_iter,
                max_rpm=self.config.max_rpm,
                memory=self.config.memory,
                cache=self.config.cache,
                name=self.config.name,
                description=self.config.description,
                tags=self.config.tags,
                version=self.config.version,
            )
            self.config = new_config
            self._agent = None  # Forzar recreación

    def remove_tool(self, tool_name: str) -> bool:
        """Remueve herramienta por nombre."""
        new_tools = [t for t in self.config.tools if t.name != tool_name]
        if len(new_tools) == len(self.config.tools):
            return False

        new_config = AgentConfig(
            role=self.config.role,
            goal=self.config.goal,
            backstory=self.config.backstory,
            model_key=self.config.model_key,
            tools=new_tools,
            verbose=self.config.verbose,
            allow_delegation=self.config.allow_delegation,
            max_iter=self.config.max_iter,
            max_rpm=self.config.max_rpm,
            memory=self.config.memory,
            cache=self.config.cache,
            name=self.config.name,
            description=self.config.description,
            tags=self.config.tags,
            version=self.config.version,
        )
        self.config = new_config
        self._agent = None
        return True

    def to_dict(self) -> Dict[str, Any]:
        """Serialización para logging/debugging."""
        return {
            "name": self.name,
            "role": self.config.role,
            "goal": self.config.goal,
            "model_key": self.config.model_key,
            "tools": [t.name for t in self.config.tools],
            "verbose": self.config.verbose,
            "allow_delegation": self.config.allow_delegation,
            "max_iter": self.config.max_iter,
            "max_rpm": self.config.max_rpm,
            "tags": list(self.config.tags),
            "version": self.config.version,
        }