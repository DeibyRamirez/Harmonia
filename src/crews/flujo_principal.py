"""Orquestador Principal - CrewAI Flow para control de flujo.

Principios:
- Single Responsibility: Solo orquesta, no define agentes/tareas
- Open/Closed: Nuevos flujos = nuevas clases Flow, sin tocar existentes
- Dependency Inversion: Depende de abstracciones (factories, specs), no implementaciones
"""
import asyncio
import uuid
from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass, field
from datetime import datetime

from crewai import Crew, Process, Flow

from src.agents.fabrica_agentes import AGENT_FACTORIES, get_agent_factory
from src.tasks.fabrica_tareas import get_pipeline, PIPELINES, list_pipelines
from src.tools.herramientas import get_available_tools
from src.tools.mcp_tools import get_mcp_tools_for_agent
from src.config.llms import LLMConfig
from src.config.model_router import model_router, TaskType, TaskComplexity
from src.config.settings import settings
from src.core.persistence import persistence, save_execution, get_execution
from src.core.message_bus import message_bus, Topics
from src.core.exceptions import CrewAssemblyError, CrewExecutionError, CrewFlowError


def _save_execution_sync(data: Dict[str, Any]) -> str:
    """Wrapper síncrono para save_execution - evita event loop issues en código síncrono."""
    try:
        return asyncio.run(save_execution(data))
    except RuntimeError:
        # Si ya hay event loop running (raro en este contexto), usar create_task
        try:
            loop = asyncio.get_running_loop()
            # En este caso no podemos esperar el resultado, solo fire-and-forget
            loop.create_task(save_execution(data))
            return data.get("crew_id", "unknown")
        except RuntimeError:
            # No hay loop running, asyncio.run debería haber funcionado
            return data.get("crew_id", "unknown")


@dataclass
class FlowConfig:
    """Configuración inmutable para un Flow."""
    tema: str
    pipeline_name: str = "standard"
    agent_models: Dict[str, str] = field(default_factory=dict)  # agent_key -> model_key
    agent_tools: Dict[str, List[str]] = field(default_factory=dict)  # agent_key -> tool_names
    use_mcp: bool = False  # Default False: MCP requiere Node.js/npx
    max_rpm: int = field(default_factory=lambda: settings.crew_max_rpm)
    memory_enabled: bool = field(default_factory=lambda: settings.crew_memory_enabled)
    cache_enabled: bool = field(default_factory=lambda: settings.crew_cache_enabled)
    verbose: bool = field(default_factory=lambda: settings.crew_verbose)
    fail_fast: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)

    # Crew de un solo agente personalizado (.md)
    custom_agent_id: Optional[str] = None
    custom_model: Optional[str] = None
    custom_tools: Optional[List[str]] = None
    # Pipeline multi-agente: [{"agent_id": "custom:slug", "task": "...", "model": "fast", "tools": [...]}, ...]
    custom_pipeline: Optional[List[Dict[str, Any]]] = None


class CrewFlow(Flow):
    """Flow para ejecución de crews con CrewAI Flow.

    Implementa el flujo de forma imperativa usando el estado del Flow.
    """

    def __init__(self, config: FlowConfig):
        super().__init__()
        self.config = config
        self.crew_id = str(uuid.uuid4())[:8]
        self.agents: Dict[str, Any] = {}
        self.tasks: List[Any] = []
        self.crew: Optional[Crew] = None
        self.results: Dict[str, Any] = {}
        self.start_time: Optional[datetime] = None
        self.end_time: Optional[datetime] = None

    def _inicializar(self) -> Dict[str, Any]:
        """Paso 1: Inicialización - Crea agentes, tareas, ensambla crew."""
        self.start_time = datetime.utcnow()

        # Persistir inicio (síncrono para evitar event loop issues)
        _save_execution_sync({
            "crew_id": self.crew_id,
            "tema": self.config.tema,
            "config": {
                "pipeline": self.config.pipeline_name,
                "agent_models": self.config.agent_models,
                "use_mcp": self.config.use_mcp,
                "custom_agent_id": self.config.custom_agent_id,
                "custom_model": self.config.custom_model,
                "custom_pipeline": self.config.custom_pipeline,
            },
            "status": "running",
        })

        message_bus.publish_sync(
            Topics.CREW_STARTED,
            {
                "crew_id": self.crew_id,
                "tema": self.config.tema,
                "pipeline": self.config.pipeline_name,
                "custom_agent_id": self.config.custom_agent_id,
            },
            correlation_id=self.crew_id,
        )

        if self.config.custom_pipeline:
            # Pipeline de varios agentes .md, encadenados por contexto
            from src.agents.custom_agents import (
                build_custom_crew_agent,
                build_custom_crew_task,
            )

            self.agents = {}
            self.tasks = []
            for index, step in enumerate(self.config.custom_pipeline):
                agent_id = str(step.get("agent_id") or "").strip()
                if not agent_id:
                    raise CrewAssemblyError(
                        f"El paso {index + 1} del pipeline no tiene agent_id"
                    )
                step_model = step.get("model") or self.config.custom_model
                step_tools = (
                    step["tools"]
                    if "tools" in step
                    else self.config.custom_tools
                )
                agent = build_custom_crew_agent(
                    agent_id,
                    model_key=step_model,
                    tools=step_tools,
                    verbose=self.config.verbose,
                    max_iter=int(step.get("max_iter") or 5),
                    max_rpm=self.config.max_rpm,
                )
                task_text = str(step.get("task") or self.config.tema)
                task = build_custom_crew_task(
                    agent,
                    task_text,
                    context=list(self.tasks) or None,
                )
                self.agents[f"custom_{index}"] = agent
                self.tasks.append(task)
            self.agent_roles = [agent.role for agent in self.agents.values()]
            pipeline_steps = []
        elif self.config.custom_agent_id:
            # Crew de un solo agente .md (integración Agent Builder → crews)
            from src.agents.custom_agents import (
                build_custom_crew_agent,
                build_custom_crew_task,
            )

            agent = build_custom_crew_agent(
                self.config.custom_agent_id,
                model_key=self.config.custom_model,
                tools=self.config.custom_tools,
                verbose=self.config.verbose,
                max_rpm=self.config.max_rpm,
            )
            self.agents = {"custom": agent}
            self.agent_roles = [agent.role]
            self.tasks = [build_custom_crew_task(agent, self.config.tema)]
            pipeline_steps = []
        else:
            # Pipeline built-in
            pipeline_steps = get_pipeline(self.config.pipeline_name)
            self.agents = self._create_agents(pipeline_steps)
            self.agent_roles = [agent.role for agent in self.agents.values()]
            self.tasks = self._create_tasks(pipeline_steps)

        # Ensamblar Crew
        self.crew = Crew(
            agents=list(self.agents.values()),
            tasks=self.tasks,
            process=Process.sequential,
            verbose=self.config.verbose,
            memory=self.config.memory_enabled,
            cache=self.config.cache_enabled,
            max_rpm=self.config.max_rpm,
            task_callback=self._on_task_completed,
        )

        return {
            "crew_id": self.crew_id,
            "agents_count": len(self.agents),
            "tasks_count": len(self.tasks),
        }

    def _ejecutar(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        """Paso 2: Ejecución del crew completo."""
        if not self.crew:
            raise CrewFlowError("Crew no inicializado")

        message_bus.publish_sync(
            Topics.CREW_RUNNING,
            {"crew_id": self.crew_id},
            correlation_id=self.crew_id,
        )

        # Primer agente arranca (para gauge agents_active / UI)
        agent_roles = getattr(self, "agent_roles", [])
        if agent_roles:
            message_bus.publish_sync(
                Topics.AGENT_STARTED,
                {"agent": agent_roles[0]},
                correlation_id=self.crew_id,
            )

        try:
            # Ejecutar con inputs
            resultado = self.crew.kickoff(inputs={"tema": self.config.tema})

            self.results["final"] = str(resultado)
            self.end_time = datetime.utcnow()
            self._record_custom_activity(True, str(resultado))

            # Publicar uso de tokens (uso: métricas Prometheus / observabilidad)
            usage = getattr(self.crew, "usage_metrics", None)
            if usage is not None:
                message_bus.publish_sync(
                    Topics.LLM_TOKENS_USED,
                    {
                        "crew_id": self.crew_id,
                        "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
                        "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                        "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                    },
                    correlation_id=self.crew_id,
                )

            # Persistir éxito (síncrono)
            _save_execution_sync({
                "crew_id": self.crew_id,
                "status": "completed",
                "result": str(resultado),
            })

            message_bus.publish_sync(
                Topics.CREW_COMPLETED,
                {
                    "crew_id": self.crew_id,
                    "result_preview": str(resultado)[:200],
                    "duration_seconds": (self.end_time - self.start_time).total_seconds() if self.start_time else 0,
                },
                correlation_id=self.crew_id,
            )

            return {"resultado": resultado, "status": "completed"}

        except Exception as e:
            self.end_time = datetime.utcnow()
            error_msg = str(e)
            self._record_custom_activity(False, error_msg)

            # Persistir error (síncrono)
            _save_execution_sync({
                "crew_id": self.crew_id,
                "status": "failed",
                "error": error_msg,
            })

            message_bus.publish_sync(
                Topics.CREW_FAILED,
                {
                    "crew_id": self.crew_id,
                    "error": error_msg,
                },
                correlation_id=self.crew_id,
            )

            raise CrewExecutionError(f"Error ejecutando crew: {error_msg}")

    def _record_custom_activity(self, success: bool, output: str) -> None:
        """Actualiza los perfiles `.md` de los agentes custom implicados."""
        if not self.config.custom_agent_id and not self.config.custom_pipeline:
            return
        try:
            from src.agents.custom_agents import record_activity

            duration = None
            if self.start_time and self.end_time:
                duration = (self.end_time - self.start_time).total_seconds()

            if self.config.custom_pipeline:
                for index, step in enumerate(self.config.custom_pipeline):
                    agent_id = str(step.get("agent_id") or "").strip()
                    if not agent_id:
                        continue
                    if ":" not in agent_id:
                        agent_id = f"custom:{agent_id}"
                    task = self.tasks[index] if index < len(self.tasks) else None
                    task_output = getattr(task, "output", None)
                    raw = getattr(task_output, "raw", None) or str(task_output or "")
                    record_activity(
                        agent_id,
                        "crew",
                        str(step.get("task") or self.config.tema),
                        raw or output,
                        success=success,
                        model=step.get("model") or self.config.custom_model,
                        duration_seconds=duration,
                    )
                return

            record_activity(
                self.config.custom_agent_id,
                "crew",
                self.config.tema,
                output,
                success=success,
                model=self.config.custom_model,
                duration_seconds=duration,
            )
        except Exception as e:
            logger.warning(f"No se pudo actualizar el perfil del agente custom: {e}")

    def _on_task_completed(self, task_output: Any) -> None:
        """Callback de CrewAI: publica eventos de tarea/agente al bus.

        Se ejecuta en el thread del crew; `publish_sync` despacha las métricas
        (sync) y el WebSocket (async, vía loop vinculado).
        """
        try:
            agent_role = getattr(task_output, "agent", "unknown")
            task_name = (
                getattr(task_output, "name", None)
                or (getattr(task_output, "description", "") or "")[:80]
                or agent_role
            )

            message_bus.publish_sync(
                Topics.TASK_COMPLETED,
                {"task": task_name, "agent": agent_role},
                correlation_id=self.crew_id,
            )
            message_bus.publish_sync(
                Topics.AGENT_COMPLETED,
                {"agent": agent_role, "task": task_name},
                correlation_id=self.crew_id,
            )

            # Siguiente agente del pipeline arranca (gauge agents_active)
            roles = getattr(self, "agent_roles", [])
            try:
                idx = roles.index(agent_role)
            except ValueError:
                idx = -1
            if 0 <= idx < len(roles) - 1:
                message_bus.publish_sync(
                    Topics.AGENT_STARTED,
                    {"agent": roles[idx + 1]},
                    correlation_id=self.crew_id,
                )
        except Exception as e:  # nunca romper el crew por telemetría
            logger.warning(f"No se pudo publicar evento de tarea: {e}")

    def _post_procesar(self, ctx: Dict[str, Any]) -> Dict[str, Any]:
        """Paso 3: Post-procesamiento (hooks, métricas, notificaciones)."""
        duration = 0
        if self.start_time and self.end_time:
            duration = (self.end_time - self.start_time).total_seconds()

        # Métricas finales
        metrics = {
            "crew_id": self.crew_id,
            "tema": self.config.tema,
            "pipeline": self.config.pipeline_name,
            "status": ctx.get("status", "unknown"),
            "duration_seconds": duration,
            "agents_used": list(self.agents.keys()),
            "tasks_completed": len([t for t in self.tasks if hasattr(t, 'output') and t.output]),
        }

        logger.info(f"Crew {self.crew_id} completed in {duration:.1f}s: {metrics['status']}")

        return {**ctx, "metrics": metrics}

    def kickoff(self, inputs: Optional[Dict] = None) -> Dict[str, Any]:
        """Ejecuta el flujo completo de forma síncrona."""
        from src.core.logging import correlation_scope

        with correlation_scope(self.crew_id):
            # Paso 1: Inicializar
            ctx = self._inicializar()

            # Paso 2: Ejecutar
            ctx = self._ejecutar(ctx)

            # Paso 3: Post-procesar
            ctx = self._post_procesar(ctx)

        return ctx

    def kickoff_async(self, inputs: Optional[Dict] = None):
        """Ejecuta el flujo de forma asíncrona (wrapper para compatibilidad)."""
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor() as executor:
            future = executor.submit(self.kickoff, inputs)
            return future.result()

    # ============================================
    # Helper Methods
    # ============================================
    def _create_agents(self, pipeline_steps: List[tuple]) -> Dict[str, Any]:
        """Crea agentes usando factories con configuración dinámica."""
        agents = {}

        for agent_key, _ in pipeline_steps:
            # Obtener factory
            factory = get_agent_factory(agent_key)

            # Determinar modelo (config > router > default)
            model_key = self.config.agent_models.get(agent_key)
            if not model_key:
                # Auto-routing basado en tipo de agente
                task_type_map = {
                    "investigador": TaskType.RESEARCH,
                    "redactor": TaskType.WRITING,
                    "revisor_codigo": TaskType.REVIEW,
                    "planificador": TaskType.PLANNING,
                    "arquitecto": TaskType.PLANNING,
                    "tester": TaskType.CODING,
                }
                task_type = task_type_map.get(agent_key, TaskType.RESEARCH)
                route = model_router.route(task_type, agent_name=agent_key)
                model_key = route.model_key

            # Obtener herramientas (config > default > MCP)
            tool_names = self.config.agent_tools.get(agent_key)
            if tool_names is None:
                tool_names = self._get_default_tools_for_agent(agent_key)

            # Combinar tools locales + MCP
            local_tools = get_available_tools(tool_names)
            mcp_tools = []
            if self.config.use_mcp:
                mcp_tools = get_mcp_tools_for_agent(
                    AGENT_FACTORIES[agent_key](modelo="reasoning").role
                )

            all_tools = local_tools + mcp_tools

            # Crear agente
            agent = factory(
                herramientas=all_tools,
                modelo=model_key,
            )
            agents[agent_key] = agent

            logger.debug(f"Created agent: {agent_key} (model={model_key}, tools={len(all_tools)})")

        return agents

    def _get_default_tools_for_agent(self, agent_key: str) -> List[str]:
        """Tools por defecto según tipo de agente (nombres reales del registry)."""
        defaults = {
            "investigador": ["read_file", "list_files", "http_get", "git_status", "git_log"],
            "redactor": ["read_file", "write_file", "list_files", "git_status"],
            "revisor_codigo": ["read_file", "list_files", "run_command", "git_diff", "git_status"],
            "planificador": ["read_file", "list_files", "git_status", "git_log"],
            "arquitecto": ["read_file", "write_file", "list_files", "git_status"],
            "tester": ["read_file", "write_file", "list_files", "run_python", "git_status"],
        }
        return defaults.get(agent_key, ["read_file", "list_files"])

    def _create_tasks(self, pipeline_steps: List[tuple]) -> List[Any]:
        """Crea tareas encadenadas según pipeline."""
        from src.tasks import fabrica_tareas

        tasks = []
        previous_task = None

        for agent_key, task_factory in pipeline_steps:
            agent = self.agents[agent_key]

            # Crear tarea inyectando agente y tarea previa
            if previous_task:
                task = task_factory(agent, previous_task, self.config.tema)
            else:
                task = task_factory(agent, self.config.tema)

            tasks.append(task)
            previous_task = task

        return tasks


# ============================================
# Funciones de Conveniencia (API Simple)
# ============================================
def validate_pipeline_config(
    pipeline: str,
    config: Optional[Dict[str, Any]],
) -> None:
    """Valida un pipeline built-in o el modo 'custom_agent'.

    Raises:
        ValueError: pipeline inexistente o agente custom inválido/faltante.
    """
    if pipeline == "custom_agent":
        agent_id = (config or {}).get("custom_agent_id")
        if not agent_id:
            raise ValueError(
                "El pipeline 'custom_agent' requiere config.custom_agent_id "
                "(p. ej. 'custom:mi-agente')"
            )
        from src.agents.custom_agents import get_custom_agent

        raw_id = str(agent_id).split(":", 1)[-1]
        if not get_custom_agent(raw_id):
            raise ValueError(f"Agente personalizado '{raw_id}' no encontrado")
        return

    if pipeline == "custom_pipeline":
        steps = (config or {}).get("custom_pipeline")
        if not isinstance(steps, list) or not steps:
            raise ValueError(
                "El pipeline 'custom_pipeline' requiere config.custom_pipeline "
                "con al menos un paso {agent_id, task}"
            )
        from src.agents.custom_agents import get_custom_agent

        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                raise ValueError(f"Paso {index + 1} inválido: debe ser un objeto")
            agent_id = str(step.get("agent_id") or "").strip()
            if not agent_id:
                raise ValueError(f"Paso {index + 1} sin agent_id")
            raw_id = agent_id.split(":", 1)[-1]
            if not get_custom_agent(raw_id):
                raise ValueError(
                    f"Paso {index + 1}: agente personalizado '{raw_id}' no encontrado"
                )
        return

    if pipeline not in PIPELINES:
        raise ValueError(
            f"Pipeline '{pipeline}' no existe. Disponibles: "
            f"{list(PIPELINES.keys()) + ['custom_agent', 'custom_pipeline']}"
        )


def ejecutar_flujo(
    tema: str,
    pipeline: str = "standard",
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Entry point simple para CLI y API.

    Args:
        tema: Tema/objetivo del crew
        pipeline: Nombre del pipeline (standard, full, code_review, research_only)
        config: Configuración adicional (agent_models, agent_tools, etc.)

    Returns:
        Dict con resultado, metrics, crew_id
    """
    flow_config = FlowConfig(
        tema=tema,
        pipeline_name=pipeline,
        **(config or {}),
    )

    flow = CrewFlow(flow_config)
    result = flow.kickoff()

    return {
        "crew_id": flow.crew_id,
        "tema": tema,
        "pipeline": pipeline,
        "resultado": result.get("resultado"),
        "metrics": result.get("metrics"),
        "status": result.get("status"),
    }


def ejecutar_flujo_async(
    tema: str,
    pipeline: str = "standard",
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Versión async para uso en FastAPI."""
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor() as executor:
        future = executor.submit(ejecutar_flujo, tema, pipeline, config)
        return future.result()


# ============================================
# Flow Variants (para casos de uso específicos)
# ============================================
class ResearchOnlyFlow(CrewFlow):
    """Flow solo investigación - Un solo agente, una tarea."""

    def __init__(self, tema: str, model: str = "reasoning"):
        config = FlowConfig(
            tema=tema,
            pipeline_name="research_only",
            agent_models={"investigador": model},
        )
        super().__init__(config)


class CodeReviewFlow(CrewFlow):
    """Flow revisión de código - Input: código/archivo previo."""

    def __init__(self, tema: str, code_context: str, model: str = "code"):
        config = FlowConfig(
            tema=tema,
            pipeline_name="code_review",
            agent_models={"revisor_codigo": model},
            metadata={"code_context": code_context},
        )
        super().__init__(config)


# ============================================
# Flow Registry (para descubrimiento dinámico)
# ============================================
FLOW_REGISTRY: Dict[str, Callable] = {
    "standard": lambda tema, **kw: CrewFlow(FlowConfig(tema=tema, pipeline_name="standard", **kw)),
    "full": lambda tema, **kw: CrewFlow(FlowConfig(tema=tema, pipeline_name="full", **kw)),
    "research_only": lambda tema, **kw: ResearchOnlyFlow(tema, **kw),
    "code_review": lambda tema, code_context="", **kw: CodeReviewFlow(tema, code_context, **kw),
}


def get_flow(flow_name: str) -> Callable:
    """Obtiene constructor de Flow por nombre."""
    if flow_name not in FLOW_REGISTRY:
        raise CrewFlowError(f"Flow '{flow_name}' no registrado")
    return FLOW_REGISTRY[flow_name]


def list_flows() -> Dict[str, Dict[str, Any]]:
    """Lista flows disponibles."""
    return {
        name: {
            "pipeline": "standard" if name == "standard" else name,
            "description": {
                "standard": "Investigación -> Propuesta -> Revisión (3 agentes)",
                "full": "Pipeline completo 6 agentes: Research, Arch, Proposal, Plan, Tests, Review",
                "research_only": "Solo investigación técnica (1 agente)",
                "code_review": "Solo revisión de código/arquitectura (1 agente)",
            }.get(name, ""),
        }
        for name in FLOW_REGISTRY.keys()
    }


# Import logger at the end to avoid circular imports
from loguru import logger