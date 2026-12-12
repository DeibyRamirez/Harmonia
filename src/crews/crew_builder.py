"""Crew Builder - Builder Pattern para construcción dinámica de crews.

Principios:
- Builder Pattern: Construcción paso a paso, configuración flexible
- Single Responsibility: Solo construye, no ejecuta
- Open/Closed: Extensible con nuevos métodos builder
- Fluent Interface: Method chaining para API limpia
"""
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field
from crewai import Crew, Process, Agent, Task
from loguru import logger

from src.agents.fabrica_agentes import AGENT_FACTORIES, get_agent_factory
from src.tasks.fabrica_tareas import get_pipeline, PIPELINES
from src.tools.herramientas import get_available_tools
from src.tools.mcp_tools import get_mcp_tools_for_agent
from src.config.llms import LLMConfig
from src.config.model_router import model_router, TaskType
from src.core.exceptions import CrewAssemblyError


@dataclass
class AgentSpec:
    """Especificación de agente para builder."""
    key: str  # Key en AGENT_FACTORIES
    model: Optional[str] = None  # Override model
    tools: Optional[List[str]] = None  # Override tools
    mcp_enabled: bool = False  # Default False: MCP requiere Node.js/npx
    config_overrides: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TaskSpec:
    """Especificación de tarea para builder."""
    factory_name: str  # Nombre de función en fabrica_tareas
    agent_key: str  # Key del agente responsable
    depends_on: Optional[str] = None  # Key de tarea previa
    config_overrides: Dict[str, Any] = field(default_factory=dict)


class CrewBuilder:
    """Builder fluido para construcción de crews personalizados.

    Uso:
        crew = (CrewBuilder()
            .add_agent("investigador", model="reasoning")
            .add_agent("redactor", model="reasoning")
            .add_task("tarea_investigar", "investigador")
            .add_task("tarea_redactar_propuesta", "redactor", depends_on="tarea_investigar")
            .set_process(Process.sequential)
            .build())
    """

    def __init__(self, name: str = "custom_crew"):
        self.name = name
        self._agent_specs: Dict[str, AgentSpec] = {}
        self._task_specs: List[TaskSpec] = []
        self._process = Process.sequential
        self._verbose = True
        self._memory = False  # Default False: ChromaDB requiere CHROMA_OPENAI_API_KEY
        self._cache = True
        self._max_rpm = 10
        self._topic = None  # Para Process.hierarchical

    # ============================================
    # Fluent API - Agents
    # ============================================
    def add_agent(
        self,
        key: str,
        model: Optional[str] = None,
        tools: Optional[List[str]] = None,
        mcp_enabled: bool = False,
        **config_overrides,
    ) -> "CrewBuilder":
        """Añade agente al crew."""
        if key not in AGENT_FACTORIES:
            raise CrewAssemblyError(
                f"Agent factory '{key}' no existe",
                details={"available": list(AGENT_FACTORIES.keys())}
            )

        self._agent_specs[key] = AgentSpec(
            key=key,
            model=model,
            tools=tools,
            mcp_enabled=mcp_enabled,
            config_overrides=config_overrides,
        )
        return self

    def add_agents(self, *specs: AgentSpec) -> "CrewBuilder":
        """Añade múltiples agentes de una vez."""
        for spec in specs:
            self.add_agent(spec.key, spec.model, spec.tools, spec.mcp_enabled, **spec.config_overrides)
        return self

    def remove_agent(self, key: str) -> "CrewBuilder":
        """Remueve agente del crew."""
        self._agent_specs.pop(key, None)
        # También remover tareas que usan este agente
        self._task_specs = [t for t in self._task_specs if t.agent_key != key]
        return self

    # ============================================
    # Fluent API - Tasks
    # ============================================
    def add_task(
        self,
        factory_name: str,
        agent_key: str,
        depends_on: Optional[str] = None,
        **config_overrides,
    ) -> "CrewBuilder":
        """Añade tarea al crew."""
        # Validar que el agente existe
        if agent_key not in self._agent_specs:
            raise CrewAssemblyError(
                f"Agente '{agent_key}' no añadido al crew",
                details={"available_agents": list(self._agent_specs.keys())}
            )

        # Validar que la factory existe
        from src.tasks import fabrica_tareas
        if not hasattr(fabrica_tareas, factory_name):
            raise CrewAssemblyError(
                f"Task factory '{factory_name}' no existe en fabrica_tareas"
            )

        # Validar nombre de tarea duplicado
        for existing_spec in self._task_specs:
            if existing_spec.factory_name == factory_name:
                raise CrewAssemblyError(
                    f"Tarea duplicada: '{factory_name}' ya existe en el crew"
                )

        self._task_specs.append(TaskSpec(
            factory_name=factory_name,
            agent_key=agent_key,
            depends_on=depends_on,
            config_overrides=config_overrides,
        ))
        return self

    def add_tasks(self, *specs: TaskSpec) -> "CrewBuilder":
        """Añade múltiples tareas."""
        for spec in specs:
            self.add_task(spec.factory_name, spec.agent_key, spec.depends_on, **spec.config_overrides)
        return self

    # ============================================
    # Fluent API - Crew Config
    # ============================================
    def set_process(self, process: Process) -> "CrewBuilder":
        """Establece proceso de ejecución."""
        self._process = process
        return self

    def set_verbose(self, verbose: bool) -> "CrewBuilder":
        self._verbose = verbose
        return self

    def set_memory(self, memory: bool) -> "CrewBuilder":
        self._memory = memory
        return self

    def set_cache(self, cache: bool) -> "CrewBuilder":
        self._cache = cache
        return self

    def set_max_rpm(self, max_rpm: int) -> "CrewBuilder":
        self._max_rpm = max_rpm
        return self

    def set_hierarchical_topic(self, topic: str) -> "CrewBuilder":
        """Configura tema para Process.hierarchical."""
        self._process = Process.hierarchical
        self._topic = topic
        return self

    # ============================================
    # Build
    # ============================================
    def build(self) -> Crew:
        """Construye el crew final."""
        if not self._agent_specs:
            raise CrewAssemblyError("No hay agentes en el crew")

        if not self._task_specs:
            raise CrewAssemblyError("No hay tareas en el crew")

        # Crear agentes
        agents = self._build_agents()

        # Crear tareas
        tasks = self._build_tasks(agents)

        # Validar que todos los agentes tienen al menos una tarea
        agent_keys_with_tasks = set(t.agent_key for t in self._task_specs)
        for agent_key in self._agent_specs:
            if agent_key not in agent_keys_with_tasks:
                logger.warning(f"Agent '{agent_key}' no tiene tareas asignadas")

        # Construir Crew
        crew_kwargs = {
            "agents": list(agents.values()),
            "tasks": tasks,
            "process": self._process,
            "verbose": self._verbose,
            "memory": self._memory,
            "cache": self._cache,
            "max_rpm": self._max_rpm,
        }

        if self._topic:
            crew_kwargs["topic"] = self._topic

        crew = Crew(**crew_kwargs)
        logger.info(f"Built crew '{self.name}': {len(agents)} agents, {len(tasks)} tasks")
        return crew

    def build_async(self) -> Crew:
        """Alias para build (compatibilidad)."""
        return self.build()

    # ============================================
    # Internal Build Methods
    # ============================================
    def _build_agents(self) -> Dict[str, Agent]:
        """Instancia todos los agentes."""
        agents = {}

        for key, spec in self._agent_specs.items():
            factory = get_agent_factory(key)

            # Determinar modelo
            model_key = spec.model
            if not model_key:
                # Auto-routing
                task_type_map = {
                    "investigador": TaskType.RESEARCH,
                    "redactor": TaskType.WRITING,
                    "revisor_codigo": TaskType.REVIEW,
                    "planificador": TaskType.PLANNING,
                    "arquitecto": TaskType.PLANNING,
                    "tester": TaskType.CODING,
                }
                task_type = task_type_map.get(key, TaskType.RESEARCH)
                route = model_router.route(task_type, agent_name=key)
                model_key = route.model_key

            # Herramientas
            tool_names = spec.tools
            if tool_names is None:
                tool_names = self._get_default_tools(key)

            local_tools = get_available_tools(tool_names)
            mcp_tools = []
            if spec.mcp_enabled:
                # Necesitamos crear agente temporal para obtener role
                temp_agent = factory(modelo=model_key)
                mcp_tools = get_mcp_tools_for_agent(temp_agent.role)

            all_tools = local_tools + mcp_tools

            # Crear agente final
            agent = factory(
                herramientas=all_tools,
                modelo=model_key,
                **spec.config_overrides,
            )
            agents[key] = agent

        return agents

    def _get_default_tools(self, agent_key: str) -> List[str]:
        defaults = {
            "investigador": ["read_file", "list_files", "http_get", "git_status", "git_log"],
            "redactor": ["read_file", "write_file", "list_files", "git_status"],
            "revisor_codigo": ["read_file", "list_files", "run_command", "git_diff", "git_status"],
            "planificador": ["read_file", "list_files", "git_status", "git_log"],
            "arquitecto": ["read_file", "write_file", "list_files", "git_status"],
            "tester": ["read_file", "write_file", "list_files", "run_python", "git_status"],
        }
        return defaults.get(agent_key, ["read_file", "list_files"])

    def _build_tasks(self, agents: Dict[str, Agent]) -> List[Task]:
        """Instancia todas las tareas con dependencias resueltas."""
        from src.tasks import fabrica_tareas

        task_instances: Dict[str, Task] = {}

        for spec in self._task_specs:
            agent = agents[spec.agent_key]
            factory_func = getattr(fabrica_tareas, spec.factory_name)

            # Resolver dependencia
            context_task = None
            if spec.depends_on:
                context_task = task_instances.get(spec.depends_on)
                if not context_task:
                    raise CrewAssemblyError(
                        f"Tarea dependiente '{spec.depends_on}' no encontrada",
                        details={"available": list(task_instances.keys())}
                    )

            # Crear tarea (necesitamos tema - se pasará en kickoff)
            # Usamos placeholder que se interpola en runtime
            if context_task:
                task = factory_func(agent, context_task, "{tema}", **spec.config_overrides)
            else:
                task = factory_func(agent, "{tema}", **spec.config_overrides)

            task_instances[spec.factory_name] = task

        # Retornar en orden de definición
        return [task_instances[spec.factory_name] for spec in self._task_specs]


# ============================================
# Preset Builders (Configuraciones comunes)
# ============================================
def build_standard_crew(tema: str = "{tema}", **overrides) -> Crew:
    """Crew estándar: Investigar -> Redactar -> Revisar."""
    return (CrewBuilder("standard")
        .add_agent("investigador", model="reasoning")
        .add_agent("redactor", model="reasoning")
        .add_agent("revisor_codigo", model="code")
        .add_task("tarea_investigar", "investigador")
        .add_task("tarea_redactar_propuesta", "redactor", depends_on="tarea_investigar")
        .add_task("tarea_revisar_codigo", "revisor_codigo", depends_on="tarea_redactar_propuesta")
        .build())


def build_full_crew(tema: str = "{tema}", **overrides) -> Crew:
    """Crew completo: 6 agentes."""
    return (CrewBuilder("full")
        .add_agent("investigador", model="reasoning")
        .add_agent("arquitecto", model="reasoning")
        .add_agent("redactor", model="reasoning")
        .add_agent("planificador", model="reasoning")
        .add_agent("tester", model="code")
        .add_agent("revisor_codigo", model="code")
        .add_task("tarea_investigar", "investigador")
        .add_task("tarea_disenar_arquitectura", "arquitecto", depends_on="tarea_investigar")
        .add_task("tarea_redactar_propuesta", "redactor", depends_on="tarea_disenar_arquitectura")
        .add_task("tarea_planificar", "planificador", depends_on="tarea_redactar_propuesta")
        .add_task("tarea_disenar_tests", "tester", depends_on="tarea_disenar_arquitectura")
        .add_task("tarea_revisar_codigo", "revisor_codigo", depends_on="tarea_disenar_tests")
        .build())


def build_research_crew(tema: str = "{tema}", **overrides) -> Crew:
    """Solo investigación."""
    return (CrewBuilder("research")
        .add_agent("investigador", model="reasoning")
        .add_task("tarea_investigar", "investigador")
        .build())


def build_code_review_crew(tema: str = "{tema}", **overrides) -> Crew:
    """Solo revisión de código."""
    return (CrewBuilder("code_review")
        .add_agent("revisor_codigo", model="code")
        .add_task("tarea_revisar_codigo", "revisor_codigo")
        .build())


def build_architecture_crew(tema: str = "{tema}", **overrides) -> Crew:
    """Arquitectura + Documentación."""
    return (CrewBuilder("architecture")
        .add_agent("investigador", model="reasoning")
        .add_agent("arquitecto", model="reasoning")
        .add_agent("redactor", model="reasoning")
        .add_task("tarea_investigar", "investigador")
        .add_task("tarea_disenar_arquitectura", "arquitecto", depends_on="tarea_investigar")
        .add_task("tarea_redactar_propuesta", "redactor", depends_on="tarea_disenar_arquitectura")
        .build())


# ============================================
# Builder from Config (para API/UI)
# ============================================
def build_crew_from_config(config: Dict[str, Any]) -> Crew:
    """Construye crew desde diccionario de configuración (JSON/YAML).

    Config schema:
    {
        "name": "my_crew",
        "process": "sequential",  # or "hierarchical"
        "verbose": true,
        "memory": true,
        "max_rpm": 10,
        "agents": [
            {"key": "investigador", "model": "reasoning", "tools": ["filesystem", "http"]},
            {"key": "redactor", "model": "reasoning"}
        ],
        "tasks": [
            {"factory": "tarea_investigar", "agent": "investigador"},
            {"factory": "tarea_redactar_propuesta", "agent": "redactor", "depends_on": "tarea_investigar"}
        ]
    }
    """
    builder = CrewBuilder(config.get("name", "from_config"))

    # Crew config
    if config.get("verbose") is not None:
        builder.set_verbose(config["verbose"])
    if config.get("memory") is not None:
        builder.set_memory(config["memory"])
    if config.get("cache") is not None:
        builder.set_cache(config["cache"])
    if config.get("max_rpm"):
        builder.set_max_rpm(config["max_rpm"])

    process_str = config.get("process", "sequential")
    if process_str == "hierarchical":
        builder.set_process(Process.hierarchical)
        if config.get("topic"):
            builder.set_hierarchical_topic(config["topic"])
    else:
        builder.set_process(Process.sequential)

    # Agents
    for agent_cfg in config.get("agents", []):
        builder.add_agent(
            key=agent_cfg["key"],
            model=agent_cfg.get("model"),
            tools=agent_cfg.get("tools"),
            mcp_enabled=agent_cfg.get("mcp_enabled", True),
            **agent_cfg.get("config_overrides", {}),
        )

    # Tasks
    for task_cfg in config.get("tasks", []):
        builder.add_task(
            factory_name=task_cfg["factory"],
            agent_key=task_cfg["agent"],
            depends_on=task_cfg.get("depends_on"),
            **task_cfg.get("config_overrides", {}),
        )

    return builder.build()


# ============================================
# Registry de Presets
# ============================================
CREW_PRESETS: Dict[str, Callable] = {
    "standard": build_standard_crew,
    "full": build_full_crew,
    "research": build_research_crew,
    "code_review": build_code_review_crew,
    "architecture": build_architecture_crew,
}


def get_crew_preset(name: str) -> Callable:
    """Obtiene builder preset por nombre."""
    if name not in CREW_PRESETS:
        raise CrewAssemblyError(f"Crew preset '{name}' no existe")
    return CREW_PRESETS[name]


def list_crew_presets() -> Dict[str, Dict[str, Any]]:
    """Lista presets disponibles."""
    return {
        "standard": {"agents": 3, "tasks": 3, "description": "Investigar -> Redactar -> Revisar"},
        "full": {"agents": 6, "tasks": 6, "description": "Pipeline completo enterprise"},
        "research": {"agents": 1, "tasks": 1, "description": "Solo investigación"},
        "code_review": {"agents": 1, "tasks": 1, "description": "Solo revisión código"},
        "architecture": {"agents": 3, "tasks": 3, "description": "Arquitectura + Docs"},
    }