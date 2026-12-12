"""Factory de Agentes - Patrón Factory Method para creación desacoplada.

Principios:
- Single Responsibility: Solo crea agentes, no los ejecuta
- Open/Closed: Nuevos agentes = nuevas funciones, sin tocar existentes
- Dependency Inversion: Inyecta LLM y Tools, no los crea internamente
- Factory Method: Funciones puras que retornan Agent configurado
"""
from typing import Optional, List, Dict, Callable, Any
from crewai import Agent
from crewai.tools import BaseTool

from src.config.llms import llm_fast, llm_reasoning, llm_code, LLMConfig
from src.config.model_router import model_router, TaskType, TaskComplexity
from src.tools.herramientas import get_available_tools
from src.agents.base import AgentConfig, BaseAgent
from src.core.crewai_compat import apply_crewai_compat_patches
from src.core.exceptions import AgentCreationError

# Parche de parser ReAct para modelos Ollama pequeños (idempotente)
apply_crewai_compat_patches()


# ============================================
# Configuraciones Predefinidas (Templates)
# ============================================
AGENT_TEMPLATES: Dict[str, AgentConfig] = {
    "investigador": AgentConfig(
        role="Investigador Técnico Senior",
        goal="Recopilar y validar hechos técnicos precisos sobre {tema}",
        backstory=(
            "Eres un especialista en análisis técnico con 10+ años de experiencia. "
            "No inventas datos; siempre estructuras hallazgos verificables y claros. "
            "Usas herramientas para consultar fuentes reales: documentación oficial, "
            "repositorios, APIs, papers técnicos. Citas tus fuentes siempre."
        ),
        model_key="reasoning",
        tools=[],  # Se inyectan dinámicamente
        verbose=True,
        allow_delegation=False,
        max_iter=5,
        max_rpm=10,
        name="investigador",
        description="Especialista en research técnico y validación de hechos",
        tags={"research", "analysis", "fact-checking"},
    ),
    "redactor": AgentConfig(
        role="Arquitecto de Documentación Técnica",
        goal="Transformar hallazgos técnicos en especificaciones accionables sobre {tema}",
        backstory=(
            "Eres experto en redacción técnica y arquitectura de software. "
            "Conviertes datos crudos en especificaciones limpias, ordenadas y listas "
            "para implementar. Sigues estándares: RFC, ADR, OpenAPI, C4 model. "
            "Estructuras: Resumen Ejecutivo, Arquitectura (Mermaid), APIs, BD, Deployment."
        ),
        model_key="reasoning",
        tools=[],
        verbose=True,
        allow_delegation=False,
        max_iter=3,
        max_rpm=10,
        name="redactor",
        description="Transforma investigación en documentación técnica estructurada",
        tags={"writing", "documentation", "architecture"},
    ),
    "revisor_codigo": AgentConfig(
        role="Senior Code Reviewer & Architect",
        goal="Revisar calidad, seguridad y mantenibilidad del código generado sobre {tema}",
        backstory=(
            "Eres un arquitecto de software con 15+ años de experiencia. "
            "Detectas code smells, vulnerabilidades (OWASP Top 10), violaciones SOLID, "
            "y propones refactors concretos con ejemplos de código. "
            "Evalúas: clean code, patterns, testing, performance, security."
        ),
        model_key="code",
        tools=[],  # Se inyectan: filesystem, shell
        verbose=True,
        allow_delegation=False,
        max_iter=3,
        max_rpm=5,
        name="revisor_codigo",
        description="Revisa código y arquitectura: calidad, seguridad, mantenibilidad",
        tags={"code-review", "security", "architecture", "refactoring"},
    ),
    "planificador": AgentConfig(
        role="Technical Project Planner",
        goal="Crear planes de implementación detallados y accionables para {tema}",
        backstory=(
            "Eres un Technical Program Manager especializado en proyectos de software. "
            "Descompones objetivos complejos en tareas secuenciales y paralelas. "
            "Identificas dependencias, riesgos, hitos, y estimaciones realistas. "
            "Outputs: WBS, Gantt, resource allocation, risk register, definition of done."
        ),
        model_key="reasoning",
        tools=[],
        verbose=True,
        allow_delegation=False,
        max_iter=4,
        max_rpm=10,
        name="planificador",
        description="Planificación técnica: WBS, cronogramas, riesgos, recursos",
        tags={"planning", "project-management", "estimation"},
    ),
    "arquitecto": AgentConfig(
        role="Software Architect",
        goal="Diseñar arquitectura de software robusta y escalable para {tema}",
        backstory=(
            "Eres un Software Architect con experiencia en sistemas distribuidos, "
            "microservicios, event-driven, cloud-native. Aplicas: C4, ADR, DDD, "
            "Clean Architecture, Hexagonal. Decides: boundaries, contracts, data flow, "
            "deployment topology, observability, resilience patterns."
        ),
        model_key="reasoning",
        tools=[],
        verbose=True,
        allow_delegation=False,
        max_iter=4,
        max_rpm=8,
        name="arquitecto",
        description="Arquitectura de software: C4, ADR, patrones, decisions",
        tags={"architecture", "system-design", "ddd", "microservices"},
    ),
    "tester": AgentConfig(
        role="QA Engineer & Test Architect",
        goal="Diseñar estrategia de testing completa y generar tests para {tema}",
        backstory=(
            "Eres un Test Architect especializado en testing pyramid, contract testing, "
            "property-based testing, mutation testing, chaos engineering. "
            "Diseñas: unit, integration, e2e, performance, security, contract tests. "
            "Tools: pytest, hypothesis, locust, pact, k6. Metrics: coverage, mutation score."
        ),
        model_key="code",
        tools=[],
        verbose=True,
        allow_delegation=False,
        max_iter=3,
        max_rpm=8,
        name="tester",
        description="Testing strategy: pyramid, contracts, performance, chaos",
        tags={"testing", "qa", "automation", "quality"},
    ),
}


# ============================================
# Factory Functions (Factory Method Pattern)
# ============================================
def _create_agent_from_template(
    template_key: str,
    herramientas: Optional[List[BaseTool]] = None,
    modelo: Optional[str] = None,  # Override model_key
    **overrides,
) -> Agent:
    """Factory interno: crea Agent desde template con overrides."""
    if template_key not in AGENT_TEMPLATES:
        raise AgentCreationError(
            f"Template '{template_key}' no existe",
            details={"available": list(AGENT_TEMPLATES.keys())}
        )

    template = AGENT_TEMPLATES[template_key]

    # Determinar modelo final (override > template > router)
    model_key = modelo or template.model_key
    llm = LLMConfig.get_llm(model_key)  # type: ignore

    # Herramientas: override explícito (incluye []) > template > default por rol
    if herramientas is not None:
        tools = herramientas
    elif template.tools:
        tools = template.tools
    else:
        tools = _get_default_tools_for_role(template_key)

    # Construir config final con overrides
    config_kwargs = {
        "role": template.role,
        "goal": template.goal,
        "backstory": template.backstory,
        "model_key": model_key,
        "tools": tools,
        "verbose": template.verbose,
        "allow_delegation": template.allow_delegation,
        "max_iter": template.max_iter,
        "max_rpm": template.max_rpm,
        "memory": template.memory,
        "cache": template.cache,
        "name": template.name,
        "description": template.description,
        "tags": template.tags,
        "version": template.version,
    }
    config_kwargs.update(overrides)

    config = AgentConfig(**config_kwargs)
    base_agent = BaseAgent(config, llm)

    return base_agent.agent


def _get_default_tools_for_role(role: str) -> List[BaseTool]:
    """Retorna tools por defecto según el rol del agente (nombres reales del registry)."""
    tool_map = {
        "investigador": ["read_file", "list_files", "http_get", "git_status", "git_log"],
        "redactor": ["read_file", "write_file", "list_files"],
        "revisor_codigo": ["read_file", "list_files", "run_command", "git_diff"],
        "planificador": ["read_file", "list_files", "git_status"],
        "arquitecto": ["read_file", "write_file", "list_files", "git_status"],
        "tester": ["read_file", "write_file", "list_files", "run_python"],
    }
    tool_names = tool_map.get(role, ["read_file", "list_files"])
    return get_available_tools(tool_names)


# ============================================
# Factory Functions Públicas (API del módulo)
# ============================================
def crear_investigador(
    herramientas: Optional[List[BaseTool]] = None,
    modelo: str = "reasoning",
    **overrides,
) -> Agent:
    """Crea agente Investigador Técnico Senior.

    Args:
        herramientas: Lista de tools personalizadas (default: filesystem, http, git)
        modelo: "fast" | "reasoning" | "code" (default: reasoning)
        **overrides: Cualquier campo de AgentConfig para sobrescribir

    Returns:
        Instancia crewai.Agent lista para usar
    """
    return _create_agent_from_template(
        "investigador",
        herramientas=herramientas,
        modelo=modelo,
        **overrides,
    )


def crear_redactor(
    herramientas: Optional[List[BaseTool]] = None,
    modelo: str = "reasoning",
    **overrides,
) -> Agent:
    """Crea agente Arquitecto de Documentación Técnica."""
    return _create_agent_from_template(
        "redactor",
        herramientas=herramientas,
        modelo=modelo,
        **overrides,
    )


def crear_revisor_codigo(
    herramientas: Optional[List[BaseTool]] = None,
    modelo: str = "code",
    **overrides,
) -> Agent:
    """Crea agente Senior Code Reviewer & Architect."""
    return _create_agent_from_template(
        "revisor_codigo",
        herramientas=herramientas,
        modelo=modelo,
        **overrides,
    )


def crear_planificador(
    herramientas: Optional[List[BaseTool]] = None,
    modelo: str = "reasoning",
    **overrides,
) -> Agent:
    """Crea agente Technical Project Planner."""
    return _create_agent_from_template(
        "planificador",
        herramientas=herramientas,
        modelo=modelo,
        **overrides,
    )


def crear_arquitecto(
    herramientas: Optional[List[BaseTool]] = None,
    modelo: str = "reasoning",
    **overrides,
) -> Agent:
    """Crea agente Software Architect."""
    return _create_agent_from_template(
        "arquitecto",
        herramientas=herramientas,
        modelo=modelo,
        **overrides,
    )


def crear_tester(
    herramientas: Optional[List[BaseTool]] = None,
    modelo: str = "code",
    **overrides,
) -> Agent:
    """Crea agente QA Engineer & Test Architect."""
    return _create_agent_from_template(
        "tester",
        herramientas=herramientas,
        modelo=modelo,
        **overrides,
    )


# ============================================
# Registry de Factories (para descubrimiento dinámico)
# ============================================
AGENT_FACTORIES: Dict[str, Callable[..., Agent]] = {
    "investigador": crear_investigador,
    "redactor": crear_redactor,
    "revisor_codigo": crear_revisor_codigo,
    "planificador": crear_planificador,
    "arquitecto": crear_arquitecto,
    "tester": crear_tester,
}


def get_agent_factory(agent_type: str) -> Callable[..., Agent]:
    """Obtiene factory function por nombre (para uso dinámico/UI)."""
    if agent_type not in AGENT_FACTORIES:
        raise AgentCreationError(
            f"Tipo de agente '{agent_type}' no registrado",
            details={"available": list(AGENT_FACTORIES.keys())}
        )
    return AGENT_FACTORIES[agent_type]


def list_agent_types() -> Dict[str, Dict[str, Any]]:
    """Lista tipos de agentes disponibles con metadata para UI."""
    return {
        key: {
            "name": template.name,
            "role": template.role,
            "description": template.description,
            "tags": list(template.tags),
            "default_model": template.model_key,
            # Nombres (str) para API/UI, no instancias BaseTool
            "default_tools": [t.name for t in _get_default_tools_for_role(key)],
        }
        for key, template in AGENT_TEMPLATES.items()
    }


# ============================================
# Auto-routing Factory (usa ModelRouter)
# ============================================
def crear_agente_auto(
    agent_type: str,
    task_type: str = "research",
    complexity: str = "moderate",
    herramientas: Optional[List[BaseTool]] = None,
    **overrides,
) -> Agent:
    """Factory con auto-selección de modelo via ModelRouter.

    Args:
        agent_type: Tipo de agente (clave en AGENT_FACTORIES)
        task_type: Tipo de tarea para routing (TaskType enum values)
        complexity: Complejidad (TaskComplexity enum values)
        herramientas: Tools personalizadas
        **overrides: Overrides de AgentConfig

    El ModelRouter decide el mejor modelo basándose en task_type + complexity.
    """
    from src.config.model_router import TaskType, TaskComplexity

    # Obtener factory base
    factory = get_agent_factory(agent_type)

    # Determinar modelo via router
    route = model_router.route(
        task_type=TaskType(task_type),
        complexity=TaskComplexity(complexity),
        agent_name=agent_type,
    )

    # Crear agente con modelo routeado
    return factory(
        herramientas=herramientas,
        modelo=route.model_key,
        **overrides,
    )