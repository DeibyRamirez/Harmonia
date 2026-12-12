# Tasks.md - Especificaciones de Tareas y Pipelines

> **Fuente de verdad**: `src/tasks/fabrica_tareas.py` → `_TASK_SPECS`, `PIPELINES`
> **Contratos**: `src/tasks/contracts.py` → `TaskSpec`, `PipelineSpec`

---

## 📋 Especificaciones de Tareas Base (TaskSpecs)

Cada tarea es un contrato inmutable (`TaskSpec`) que define:
- **Qué hacer** (`description`)
- **Qué entregar** (`expected_output`)
- **Quién la hace** (`agent_role`, `agent_name`)
- **De qué depende** (`context_tasks`)
- **Formato de salida** (`output_format`, `output_file`)

---

## 1. TaskSpec: `investigar`

```python
TaskSpec(
    name="investigar",
    description="""
Analiza los requisitos, riesgos y componentes clave de: {tema}.
Identifica al menos 3 puntos críticos. Usa herramientas para validar datos
consultando documentación oficial, repositorios, y fuentes técnicas confiables.
""",
    expected_output="""
Lista estructurada en Markdown con:
1. Resumen ejecutivo (3 líneas)
2. Componentes clave (tabla: nombre, descripción, criticidad)
3. Riesgos técnicos (lista con severidad: Crítico/Alto/Medio/Bajo)
4. Requisitos funcionales y no funcionales
5. Referencias/fuentes consultadas (con URLs)
""",
    agent_role="Investigador Técnico Senior",
    agent_name="investigador",
    context_tasks=[],
    priority="HIGH",
    timeout_seconds=300,
    output_format="MARKDOWN",
    output_file="outputs/investigacion_{tema}.md",
    tags={"research", "analysis", "phase-1"},
    template_vars={"tema": "{tema}"},
    tools=["filesystem", "http", "git"],
)
```

**Variables de Plantilla**: `{tema}` → Se interpola en runtime

**Agente Responsable**: `investigador` (Investigador Técnico Senior)

**Herramientas Requeridas**: `filesystem` (read_file, list_files), `http` (http_get), `git` (git_log, git_diff)

---

## 2. TaskSpec: `redactar_propuesta`

```python
TaskSpec(
    name="redactar_propuesta",
    description="""
Usando EXCLUSIVAMENTE los hallazgos de la investigación previa,
redacta una propuesta técnica final para: {tema}.
Incluye: arquitectura, stack, APIs, BD, deployment, testing, seguridad.
""",
    expected_output="""
Documento técnico completo en Markdown con secciones:
1. Resumen Ejecutivo
2. Arquitectura (diagrama Mermaid C4)
3. Stack Tecnológico (tabla justificada)
4. Diseño de APIs (OpenAPI spec)
5. Modelo de Datos (ERD Mermaid)
6. Plan de Despliegue (Docker/K8s)
7. Testing Strategy
8. Consideraciones de Seguridad
9. Próximos Pasos
""",
    agent_role="Arquitecto de Documentación Técnica",
    agent_name="redactor",
    context_tasks=["investigar"],
    priority="HIGH",
    timeout_seconds=300,
    output_format="MARKDOWN",
    output_file="outputs/propuesta_tecnica_{tema}.md",
    tags={"writing", "documentation", "phase-2"},
    template_vars={"tema": "{tema}"},
    tools=["filesystem"],
)
```

**Dependencias**: `investigar` (recibe output vía `context`)

**Agente Responsable**: `redactor` (Arquitecto de Documentación Técnica)

---

## 3. TaskSpec: `revisar_codigo`

```python
TaskSpec(
    name="revisar_codigo",
    description="""
Revisa la propuesta técnica generada para {tema}.
Evalúa: principios SOLID, patrones de diseño, seguridad (OWASP),
performance, mantenibilidad, testing. Propón mejoras concretas con ejemplos.
""",
    expected_output="""
Informe de revisión en Markdown:
1. Puntuación global (1-10)
2. Hallazgos por categoría (Crítico/Alto/Medio/Bajo)
3. Código de ejemplo para fixes críticos
4. Recomendaciones de refactor con patrones
""",
    agent_role="Senior Code Reviewer & Architect",
    agent_name="revisor_codigo",
    context_tasks=["redactar_propuesta"],
    priority="NORMAL",
    timeout_seconds=240,
    output_format="MARKDOWN",
    output_file="outputs/revision_codigo_{tema}.md",
    tags={"review", "code-quality", "security", "phase-3"},
    template_vars={"tema": "{tema}"},
    tools=["filesystem", "shell"],
)
```

**Dependencias**: `redactar_propuesta`

**Agente Responsable**: `revisor_codigo` (Senior Code Reviewer & Architect)

---

## 4. TaskSpec: `planificar`

```python
TaskSpec(
    name="planificar",
    description="""
Crea un plan de implementación detallado para {tema} basado en la propuesta técnica.
Incluye: WBS, cronograma con hitos, estimación de esfuerzo (story points),
asignación de recursos, registro de riesgos, definition of done por tarea.
""",
    expected_output="""
Plan de proyecto en Markdown:
1. WBS jerárquico (Epics -> Stories -> Tasks)
2. Cronograma (Gantt en Mermaid)
3. Estimaciones (tabla: tarea, story points, responsable, dependencias)
4. Riesgos y mitigaciones
5. Definition of Done por historia
6. Métricas de seguimiento (velocity, burndown)
""",
    agent_role="Technical Project Planner",
    agent_name="planificador",
    context_tasks=["redactar_propuesta"],
    priority="NORMAL",
    timeout_seconds=240,
    output_format="MARKDOWN",
    output_file="outputs/plan_implementacion_{tema}.md",
    tags={"planning", "project-management", "phase-2b"},
    template_vars={"tema": "{tema}"},
    tools=["filesystem"],
)
```

---

## 5. TaskSpec: `disenar_arquitectura`

```python
TaskSpec(
    name="disenar_arquitectura",
    description="""
Diseña la arquitectura de software para {tema} aplicando:
C4 Model (Context, Containers, Components, Code),
ADR (Architecture Decision Records), DDD (Bounded Contexts),
Clean/Hexagonal Architecture. Define: límites, contratos, flujo de datos,
topología de despliegue, observabilidad, patrones de resiliencia.
""",
    expected_output="""
Documento de arquitectura en Markdown:
1. Contexto del sistema (C4 Level 1 - Mermaid)
2. Contenedores (C4 Level 2 - Mermaid)
3. Componentes clave (C4 Level 3 - Mermaid)
4. ADRs (tablas: decisión, contexto, consecuencias)
5. Bounded Contexts (DDD)
6. Contratos de APIs (OpenAPI)
7. Modelo de datos (ERD Mermaid)
8. Deployment topology
9. Observability stack
10. Resilience patterns (circuit breaker, retry, bulkhead)
""",
    agent_role="Software Architect",
    agent_name="arquitecto",
    context_tasks=["investigar"],
    priority="HIGH",
    timeout_seconds=300,
    output_format="MARKDOWN",
    output_file="outputs/arquitectura_{tema}.md",
    tags={"architecture", "system-design", "ddd", "phase-2a"},
    template_vars={"tema": "{tema}"},
    tools=["filesystem", "git"],
)
```

---

## 6. TaskSpec: `disenar_tests`

```python
TaskSpec(
    name="disenar_tests",
    description="""
Diseña estrategia de testing completa para {tema} aplicando Testing Pyramid:
Unit (70%), Integration (20%), E2E (10%), Contract, Performance, Security, Chaos.
Define: herramientas, fixtures, test data strategy, CI/CD integration,
métricas de calidad (coverage, mutation score, flakiness).
""",
    expected_output="""
Estrategia de testing en Markdown:
1. Testing Pyramid visual (Mermaid)
2. Unit tests: estructura, naming, coverage targets
3. Integration tests: testcontainers, contract testing (Pact)
4. E2E tests: Playwright/Cypress, critical paths
5. Performance tests: k6/Locust, SLIs/SLOs
6. Security tests: SAST, DAST, dependency scanning
7. Chaos engineering: Litmus/Gremlin, experiments
8. CI/CD pipeline: stages, gates, quality gates
9. Métricas: coverage, mutation score, test execution time
10. Test data management strategy
""",
    agent_role="QA Engineer & Test Architect",
    agent_name="tester",
    context_tasks=["disenar_arquitectura", "planificar"],
    priority="NORMAL",
    timeout_seconds=240,
    output_format="MARKDOWN",
    output_file="outputs/estrategia_testing_{tema}.md",
    tags={"testing", "qa", "quality", "phase-3"},
    template_vars={"tema": "{tema}"},
    tools=["filesystem", "shell"],
)
```

---

## 🔗 Pipelines Predefinidos

### Pipeline: `standard` (3 agentes, 3 tareas)
```
investigador (investigar)
    ↓
redactor (redactar_propuesta) ← context: investigar
    ↓
revisor_codigo (revisar_codigo) ← context: redactar_propuesta
```
**Uso**: Documentación técnica estándar, specs de features

---

### Pipeline: `full` (6 agentes, 6 tareas)
```
investigador (investigar)
    ↓
arquitecto (disenar_arquitectura) ← context: investigar
    ↓
redactor (redactar_propuesta) ← context: disenar_arquitectura
    ↓
planificador (planificar) ← context: redactar_propuesta
    ↓
tester (disenar_tests) ← context: disenar_arquitectura + planificar
    ↓
revisor_codigo (revisar_codigo) ← context: disenar_tests
```
**Uso**: Proyectos enterprise, arquitectura completa + plan + tests + review

---

### Pipeline: `research_only` (1 agente, 1 tarea)
```
investigador (investigar)
```
**Uso**: Investigación rápida, fact-checking, análisis de viabilidad

---

### Pipeline: `code_review` (1 agente, 1 tarea)
```
revisor_codigo (revisar_codigo)
```
**Uso**: Revisar PRs, código legacy, auditorías de seguridad

---

### Pipeline: `architecture` (3 agentes, 3 tareas)
```
investigador (investigar)
    ↓
arquitecto (disenar_arquitectura) ← context: investigar
    ↓
redactor (redactar_propuesta) ← context: disenar_arquitectura
```
**Uso**: Diseño de arquitectura + documentación técnica

---

## 🔧 Crear Pipeline Personalizado

### Via Código (Python)
```python
from src.tasks.fabrica_tareas import register_pipeline
from src.agents.fabrica_agentes import AGENT_FACTORIES
from src.tasks import fabrica_tareas

# Definir pasos: (agent_key, task_factory_function)
custom_steps = [
    ("investigador", fabrica_tareas.tarea_investigar),
    ("mi_agente", fabrica_tareas.tarea_mi_tarea),  # Requiere task factory registrada
]

register_pipeline("mi_pipeline", custom_steps)
```

### Via Config JSON (API/CLI)
```json
{
  "name": "mi_pipeline",
  "process": "sequential",
  "agents": [
    {"key": "investigador", "model": "reasoning"},
    {"key": "redactor", "model": "reasoning"}
  ],
  "tasks": [
    {"factory": "tarea_investigar", "agent": "investigador"},
    {"factory": "tarea_redactar_propuesta", "agent": "redactor", "depends_on": "tarea_investigar"}
  ]
}
```

```bash
# CLI
python main.py run "Mi tema" --pipeline mi_pipeline --config pipeline.json
```

---

## 📝 Contrato Formal (TaskSpec Schema)

```python
# src/tasks/contracts.py
class TaskSpec(BaseModel):
    name: str                    # Único, identifica la tarea
    description: str             # Qué hacer (con {vars})
    expected_output: str         # Formato y contenido esperado
    agent_role: str              # Debe coincidir con Agent.role
    agent_name: Optional[str]    # Nombre específico del agente
    context_tasks: List[str]     # Nombres de tareas previas (dependencias)
    depends_on: List[str]        # Alias para compatibilidad
    priority: TaskPriority       # LOW, NORMAL, HIGH, CRITICAL
    max_retries: int             # 0-5
    timeout_seconds: int         # 30-3600
    async_execution: bool        # Paralelo si no hay deps
    output_format: OutputFormat  # MARKDOWN, JSON, YAML, PYTHON, TEXT, MERMAID, OPENAPI
    output_file: Optional[str]   # Path relativo: outputs/archivo_{tema}.md
    output_schema: Optional[Dict]# JSON Schema para validar output estructurado
    template_vars: Dict[str, str]# Variables para interpolación {var}
    tags: Set[str]               # Para filtrado/búsqueda
    version: str                 # Semver de la spec
    metadata: Dict               # Extensible
```

**Interpolación de Variables**:
```python
# En runtime, se reemplaza {tema} en description, expected_output, output_file
spec.interpolate({"tema": "Arquitectura de microservicios"})
# description: "Analiza... de: Arquitectura de microservicios."
# output_file: "outputs/investigacion_Arquitectura de microservicios.md"
```

---

## 📊 PipelineSpec (Orquestación Completa)

```python
class PipelineSpec(BaseModel):
    name: str
    description: str
    version: str
    tasks: List[TaskSpec]           # En orden de definición
    default_agent_model: str        # "reasoning"
    max_parallel_tasks: int         # 1 (secuencial) a 10
    fail_fast: bool                 # True
    memory_enabled: bool            # True
    tags: Set[str]
```

**Orden de Ejecución Automático** (Kahn's Algorithm):
```python
pipeline.get_execution_order()
# Returns: List[List[str]] - Cada sublista = tareas paralelas
# Ej: [["investigar"], ["disenar_arquitectura"], ["redactar_propuesta", "planificar"], ["disenar_tests"], ["revisar_codigo"]]
```

---

## 📁 Archivos de Salida Generados

| Tarea | Archivo | Formato |
|-------|---------|---------|
| `investigar` | `outputs/investigacion_{tema}.md` | Markdown |
| `redactar_propuesta` | `outputs/propuesta_tecnica_{tema}.md` | Markdown |
| `revisar_codigo` | `outputs/revision_codigo_{tema}.md` | Markdown |
| `planificar` | `outputs/plan_implementacion_{tema}.md` | Markdown |
| `disenar_arquitectura` | `outputs/arquitectura_{tema}.md` | Markdown |
| `disenar_tests` | `outputs/estrategia_testing_{tema}.md` | Markdown |

**Directorio**: `./outputs/` (creado automáticamente)

---

## 🔄 Extender con Nueva Tarea

```python
# 1. Añadir TaskSpec en _create_task_specs() (fabrica_tareas.py)
"mi_tarea": TaskSpec(
    name="mi_tarea",
    description="Descripción con {tema}...",
    expected_output="Formato de salida...",
    agent_role="Mi Rol Personalizado",
    agent_name="mi_agente",
    context_tasks=["tarea_previa"],  # Dependencias
    # ... resto de campos
),

# 2. Añadir factory function
def tarea_mi_tarea(agente, tarea_previa=None, tema="{tema}", **overrides):
    return _create_task_from_spec("mi_tarea", agente, tarea_previa, tema, **overrides)

# 3. Registrar en pipeline
register_pipeline("mi_pipeline", [
    ("investigador", tarea_investigar),
    ("mi_agente", tarea_mi_tarea),  # Depende de investigar automáticamente
])
```

---

## 📋 Validación de Contratos

```python
# Validación automática al crear TaskSpec
spec = TaskSpec(...)
# - name único en pipeline
# - agent_role existe en AGENT_TEMPLATES
# - context_tasks referencian tareas existentes
# - output_file usa {vars} válidas
# - timeout_seconds en rango [30, 3600]
```

**Errores Comunes**:
| Error | Causa | Solución |
|-------|-------|----------|
| `TaskCreationError: agent_role no existe` | Typo en `agent_role` | Verificar `AgentConfig.role` exacto |
| `TaskDependencyError: Circular dependency` | Ciclo en `context_tasks` | Revisar grafo de dependencias |
| `TaskCreationError: output_file invalid` | Variable `{var}` no en `template_vars` | Añadir a `template_vars` |

---

## 🔗 Referencias Cruzadas

| Documento | Relación |
|-----------|----------|
| `agents.md` | Agentes que ejecutan estas tareas |
| `architecture.md` | Flujo de datos entre tareas (C4) |
| `api.md` | Endpoints `/tasks/pipelines`, `/tasks/specs` |
| `testing.md` | Tests para validar TaskSpecs y pipelines |

---

> **Mantenimiento**: Sincronizar con `src/tasks/fabrica_tareas.py` y `src/tasks/contracts.py` tras cambios.