"""Factory de Tareas - Crea instancias crewai.Task desde especificaciones.

Principios:
- Single Responsibility: Solo crea tareas, no las ejecuta
- Factory Method: Funciones puras que retornan Task configurada
- Dependency Injection: Recibe agente ya creado, no lo instancia
- Open/Closed: Nuevas tareas = nuevas funciones, sin tocar existentes
"""
from typing import Optional, List, Dict, Any, Callable
from crewai import Task, Agent
from src.tasks.contracts import (
    TaskSpec, TaskContext, PipelineSpec,
    OutputFormat, TaskPriority,
    PIPELINE_SPECS, register_pipeline as register_pipeline_spec, get_pipeline_spec
)
from src.core.exceptions import TaskCreationError


# ============================================
# Task Specs Predefinidas (como datos, no código duro)
# ============================================
def _create_task_specs() -> Dict[str, TaskSpec]:
    """Define todas las TaskSpecs base del sistema."""
    return {
        "investigar": TaskSpec(
            name="investigar",
            description=(
                "Analiza los requisitos, riesgos y componentes clave de: {tema}. "
                "Identifica al menos 3 puntos críticos. Usa herramientas para validar datos "
                "consultando documentación oficial, repositorios, y fuentes técnicas confiables."
            ),
            expected_output=(
                "Lista estructurada en Markdown con:\n"
                "1. Resumen ejecutivo (3 líneas)\n"
                "2. Componentes clave (tabla: nombre, descripción, criticidad)\n"
                "3. Riesgos técnicos (lista con severidad: Crítico/Alto/Medio/Bajo)\n"
                "4. Requisitos funcionales y no funcionales\n"
                "5. Referencias/fuentes consultadas (con URLs)"
            ),
            agent_role="Investigador Técnico Senior",
            agent_name="investigador",
            context_tasks=[],
            priority=TaskPriority.HIGH,
            timeout_seconds=300,
            output_format=OutputFormat.MARKDOWN,
            output_file="outputs/investigacion_{tema}.md",
            tags={"research", "analysis", "phase-1"},
            template_vars={"tema": "{tema}"},
            tools=["filesystem", "http", "git"],
        ),
        "redactar_propuesta": TaskSpec(
            name="redactar_propuesta",
            description=(
                "Usando EXCLUSIVAMENTE los hallazgos de la investigación previa, "
                "redacta una propuesta técnica final para: {tema}. "
                "Incluye: arquitectura, stack, APIs, BD, deployment, testing, seguridad."
            ),
            expected_output=(
                "Documento técnico completo en Markdown con secciones:\n"
                "1. Resumen Ejecutivo\n"
                "2. Arquitectura (diagrama Mermaid C4)\n"
                "3. Stack Tecnológico (tabla justificada)\n"
                "4. Diseño de APIs (OpenAPI spec)\n"
                "5. Modelo de Datos (ERD Mermaid)\n"
                "6. Plan de Despliegue (Docker/K8s)\n"
                "7. Testing Strategy\n"
                "8. Consideraciones de Seguridad\n"
                "9. Próximos Pasos"
            ),
            agent_role="Arquitecto de Documentación Técnica",
            agent_name="redactor",
            context_tasks=["investigar"],
            priority=TaskPriority.HIGH,
            timeout_seconds=300,
            output_format=OutputFormat.MARKDOWN,
            output_file="outputs/propuesta_tecnica_{tema}.md",
            tags={"writing", "documentation", "phase-2"},
            template_vars={"tema": "{tema}"},
            tools=["filesystem"],
        ),
        "revisar_codigo": TaskSpec(
            name="revisar_codigo",
            description=(
                "Revisa la propuesta técnica generada para {tema}. "
                "Evalúa: principios SOLID, patrones de diseño, seguridad (OWASP), "
                "performance, mantenibilidad, testing. Propón mejoras concretas con ejemplos."
            ),
            expected_output=(
                "Informe de revisión en Markdown:\n"
                "1. Puntuación global (1-10)\n"
                "2. Hallazgos por categoría (Crítico/Alto/Medio/Bajo)\n"
                "3. Código de ejemplo para fixes críticos\n"
                "4. Recomendaciones de refactor con patrones"
            ),
            agent_role="Senior Code Reviewer & Architect",
            agent_name="revisor_codigo",
            context_tasks=["redactar_propuesta"],
            priority=TaskPriority.NORMAL,
            timeout_seconds=240,
            output_format=OutputFormat.MARKDOWN,
            output_file="outputs/revision_codigo_{tema}.md",
            tags={"review", "code-quality", "security", "phase-3"},
            template_vars={"tema": "{tema}"},
            tools=["filesystem", "shell"],
        ),
        "planificar": TaskSpec(
            name="planificar",
            description=(
                "Crea un plan de implementación detallado para {tema} basado en la propuesta técnica. "
                "Incluye: WBS (Work Breakdown Structure), cronograma con hitos, "
                "estimación de esfuerzo (story points), asignación de recursos, "
                "registro de riesgos, definition of done por tarea."
            ),
            expected_output=(
                "Plan de proyecto en Markdown:\n"
                "1. WBS jerárquico (Epics -> Stories -> Tasks)\n"
                "2. Cronograma (Gantt en Mermaid)\n"
                "3. Estimaciones (tabla: tarea, story points, responsable, dependencias)\n"
                "4. Riesgos y mitigaciones\n"
                "5. Definition of Done por historia\n"
                "6. Métricas de seguimiento (velocity, burndown)"
            ),
            agent_role="Technical Project Planner",
            agent_name="planificador",
            context_tasks=["redactar_propuesta"],
            priority=TaskPriority.NORMAL,
            timeout_seconds=240,
            output_format=OutputFormat.MARKDOWN,
            output_file="outputs/plan_implementacion_{tema}.md",
            tags={"planning", "project-management", "phase-2b"},
            template_vars={"tema": "{tema}"},
            tools=["filesystem"],
        ),
        "disenar_arquitectura": TaskSpec(
            name="disenar_arquitectura",
            description=(
                "Diseña la arquitectura de software para {tema} aplicando: "
                "C4 Model (Context, Containers, Components, Code), "
                "ADR (Architecture Decision Records), DDD (Bounded Contexts), "
                "Clean/Hexagonal Architecture. Define: límites, contratos, flujo de datos, "
                "topología de despliegue, observabilidad, patrones de resiliencia."
            ),
            expected_output=(
                "Documento de arquitectura en Markdown:\n"
                "1. Contexto del sistema (C4 Level 1 - Mermaid)\n"
                "2. Contenedores (C4 Level 2 - Mermaid)\n"
                "3. Componentes clave (C4 Level 3 - Mermaid)\n"
                "4. ADRs (tablas: decisión, contexto, consecuencias)\n"
                "5. Bounded Contexts (DDD)\n"
                "6. Contratos de APIs (OpenAPI)\n"
                "7. Modelo de datos (ERD)\n"
                "8. Deployment topology\n"
                "9. Observability stack\n"
                "10. Resilience patterns (circuit breaker, retry, bulkhead)"
            ),
            agent_role="Software Architect",
            agent_name="arquitecto",
            context_tasks=["investigar"],
            priority=TaskPriority.HIGH,
            timeout_seconds=300,
            output_format=OutputFormat.MARKDOWN,
            output_file="outputs/arquitectura_{tema}.md",
            tags={"architecture", "system-design", "ddd", "phase-2a"},
            template_vars={"tema": "{tema}"},
            tools=["filesystem", "git"],
        ),
        "disenar_tests": TaskSpec(
            name="disenar_tests",
            description=(
                "Diseña estrategia de testing completa para {tema} aplicando Testing Pyramid: "
                "Unit (70%), Integration (20%), E2E (10%), Contract, Performance, Security, Chaos. "
                "Define: herramientas, fixtures, test data strategy, CI/CD integration, "
                "métricas de calidad (coverage, mutation score, flakiness)."
            ),
            expected_output=(
                "Estrategia de testing en Markdown:\n"
                "1. Testing Pyramid visual (Mermaid)\n"
                "2. Unit tests: estructura, naming, coverage targets\n"
                "3. Integration tests: testcontainers, contract testing (Pact)\n"
                "4. E2E tests: Playwright/Cypress, critical paths\n"
                "5. Performance tests: k6/Locust, SLIs/SLOs\n"
                "6. Security tests: SAST, DAST, dependency scanning\n"
                "7. Chaos engineering: Litmus/Gremlin, experiments\n"
                "8. CI/CD pipeline: stages, gates, quality gates\n"
                "9. Métricas: coverage, mutation score, test execution time\n"
                "10. Test data management strategy"
            ),
            agent_role="QA Engineer & Test Architect",
            agent_name="tester",
            context_tasks=["disenar_arquitectura", "planificar"],
            priority=TaskPriority.NORMAL,
            timeout_seconds=240,
            output_format=OutputFormat.MARKDOWN,
            output_file="outputs/estrategia_testing_{tema}.md",
            tags={"testing", "qa", "quality", "phase-3"},
            template_vars={"tema": "{tema}"},
            tools=["filesystem", "shell"],
        ),
    }


# Registrar specs al importar
_TASK_SPECS = _create_task_specs()


# ============================================
# Factory Functions (Factory Method Pattern)
# ============================================
def _create_task_from_spec(
    spec_key: str,
    agent: Agent,
    context_task: Optional[Task] = None,
    tema: str = "{tema}",
    **overrides,
) -> Task:
    """Factory interno: crea Task desde spec con agente inyectado."""
    if spec_key not in _TASK_SPECS:
        raise TaskCreationError(
            f"Task spec '{spec_key}' no existe",
            details={"available": list(_TASK_SPECS.keys())}
        )

    spec = _TASK_SPECS[spec_key]

    # Interpolar variables de plantilla
    interpolated_spec = spec.interpolate({"tema": tema})

    # Resolver contexto: si se pasa context_task, úsalo; si no, usa spec.context_tasks (nombres)
    context = []
    if context_task:
        context = [context_task]
    # Nota: context_tasks por nombres se resuelve en CrewAI Flow / orquestador

    # Construir kwargs para crewai.Task
    kwargs = interpolated_spec.to_crewai_kwargs(agent)
    kwargs["context"] = context

    # Aplicar overrides
    for key, value in overrides.items():
        if hasattr(kwargs, key) or key in ["description", "expected_output", "output_file", "async_execution"]:
            kwargs[key] = value

    return Task(**kwargs)


# ============================================
# Factory Functions Públicas
# ============================================
def tarea_investigar(
    agente_investigador: Agent,
    tema: str = "{tema}",
    **overrides,
) -> Task:
    """Crea tarea de investigación técnica."""
    return _create_task_from_spec("investigar", agente_investigador, None, tema, **overrides)


def tarea_redactar_propuesta(
    agente_redactor: Agent,
    tarea_previa: Task,
    tema: str = "{tema}",
    **overrides,
) -> Task:
    """Crea tarea de redacción de propuesta técnica."""
    return _create_task_from_spec("redactar_propuesta", agente_redactor, tarea_previa, tema, **overrides)


def tarea_revisar_codigo(
    agente_revisor: Agent,
    tarea_previa: Task,
    tema: str = "{tema}",
    **overrides,
) -> Task:
    """Crea tarea de revisión de código/arquitectura."""
    return _create_task_from_spec("revisar_codigo", agente_revisor, tarea_previa, tema, **overrides)


def tarea_planificar(
    agente_planificador: Agent,
    tarea_previa: Task,
    tema: str = "{tema}",
    **overrides,
) -> Task:
    """Crea tarea de planificación de implementación."""
    return _create_task_from_spec("planificar", agente_planificador, tarea_previa, tema, **overrides)


def tarea_disenar_arquitectura(
    agente_arquitecto: Agent,
    tarea_previa: Task,
    tema: str = "{tema}",
    **overrides,
) -> Task:
    """Crea tarea de diseño de arquitectura."""
    return _create_task_from_spec("disenar_arquitectura", agente_arquitecto, tarea_previa, tema, **overrides)


def tarea_disenar_tests(
    agente_tester: Agent,
    tarea_previa: Task,
    tema: str = "{tema}",
    **overrides,
) -> Task:
    """Crea tarea de diseño de estrategia de testing."""
    return _create_task_from_spec("disenar_tests", agente_tester, tarea_previa, tema, **overrides)


# ============================================
# Pipeline Definitions (Composición de tareas)
# ============================================
def _build_pipeline_standard() -> List[tuple]:
    """Pipeline estándar: Investigar -> Redactar -> Revisar."""
    return [
        ("investigador", tarea_investigar),
        ("redactor", tarea_redactar_propuesta),
        ("revisor_codigo", tarea_revisar_codigo),
    ]


def _build_pipeline_full() -> List[tuple]:
    """Pipeline completo: Investigar -> Arquitectura -> Redactar -> Planificar -> Tests -> Revisar."""
    return [
        ("investigador", tarea_investigar),
        ("arquitecto", tarea_disenar_arquitectura),
        ("redactor", tarea_redactar_propuesta),
        ("planificador", tarea_planificar),
        ("tester", tarea_disenar_tests),
        ("revisor_codigo", tarea_revisar_codigo),
    ]


def _build_pipeline_code_review() -> List[tuple]:
    """Pipeline solo revisión: Revisar (asume input previo)."""
    return [
        ("revisor_codigo", tarea_revisar_codigo),
    ]


def _build_pipeline_research_only() -> List[tuple]:
    """Solo investigación."""
    return [
        ("investigador", tarea_investigar),
    ]


# Pipeline registry
PIPELINES: Dict[str, List[tuple]] = {
    "standard": _build_pipeline_standard(),
    "full": _build_pipeline_full(),
    "code_review": _build_pipeline_code_review(),
    "research_only": _build_pipeline_research_only(),
}


def get_pipeline(name: str) -> List[tuple]:
    """Obtiene pipeline por nombre."""
    if name not in PIPELINES:
        raise TaskCreationError(
            f"Pipeline '{name}' no existe",
            details={"available": list(PIPELINES.keys())}
        )
    return PIPELINES[name]


def list_pipelines() -> Dict[str, Dict[str, Any]]:
    """Lista pipelines disponibles con metadata."""
    return {
        name: {
            "steps": len(steps),
            "agents": [step[0] for step in steps],
            "tasks": [step[1].__name__ for step in steps],
        }
        for name, steps in PIPELINES.items()
    }


def register_pipeline_steps(name: str, steps: List[tuple]) -> None:
    """Registra un pipeline personalizado."""
    if name in PIPELINES:
        raise TaskCreationError(f"Pipeline '{name}' ya existe")
    PIPELINES[name] = steps


# ============================================
# Backward Compatibility Aliases
# ============================================
PIPELINE_STANDARD = get_pipeline("standard")
PIPELINE_FULL = get_pipeline("full")
PIPELINE_CODE_REVIEW = get_pipeline("code_review")

# ============================================
# PipelineSpec Registration (para API/UI)
# ============================================
def _register_pipeline_specs() -> None:
    """Registra PipelineSpecs para descubrimiento via API."""
    # Standard
    standard_spec = PipelineSpec(
        name="standard",
        description="Pipeline estándar: Investigación -> Propuesta -> Revisión",
        tasks=[
            _TASK_SPECS["investigar"],
            _TASK_SPECS["redactar_propuesta"],
            _TASK_SPECS["revisar_codigo"],
        ],
        tags={"standard", "production-ready"},
    )
    register_pipeline_spec(standard_spec)

    # Full
    full_spec = PipelineSpec(
        name="full",
        description="Pipeline completo: Research -> Architecture -> Proposal -> Plan -> Tests -> Review",
        tasks=[
            _TASK_SPECS["investigar"],
            _TASK_SPECS["disenar_arquitectura"],
            _TASK_SPECS["redactar_propuesta"],
            _TASK_SPECS["planificar"],
            _TASK_SPECS["disenar_tests"],
            _TASK_SPECS["revisar_codigo"],
        ],
        tags={"full", "comprehensive", "enterprise"},
    )
    register_pipeline_spec(full_spec)

    # Code Review
    review_spec = PipelineSpec(
        name="code_review",
        description="Solo revisión de código/arquitectura existente",
        tasks=[_TASK_SPECS["revisar_codigo"]],
        tags={"review", "quick"},
    )
    register_pipeline_spec(review_spec)

    # Research Only
    research_spec = PipelineSpec(
        name="research_only",
        description="Solo investigación técnica",
        tasks=[_TASK_SPECS["investigar"]],
        tags={"research", "quick"},
    )
    register_pipeline_spec(research_spec)


# Auto-registrar al importar
_register_pipeline_specs()