# Agents.md - Catálogo de Agentes del Sistema

> **Fuente de verdad**: `src/agents/fabrica_agentes.py` → `AGENT_TEMPLATES`
> **Auto-generable**: `python -m src.agents.list_agents > docs/agents.md`

---

## 📋 Resumen de Agentes Built-in

| Key | Nombre | Rol | Modelo Default | Tools Default (nombres reales del registry) | Tags |
|-----|--------|-----|----------------|---------------|------|
| `investigador` | Investigador Técnico Senior | Investigador Técnico Senior | reasoning | read_file, list_files, http_get, git_status, git_log | research, analysis, fact-checking |
| `redactor` | Arquitecto de Documentación | Arquitecto de Documentación Técnica | reasoning | read_file, write_file, list_files, git_status | writing, documentation, architecture |
| `revisor_codigo` | Senior Code Reviewer | Senior Code Reviewer & Architect | code | read_file, list_files, run_command, git_diff, git_status | code-review, security, architecture, refactoring |
| `planificador` | Technical Project Planner | Technical Project Planner | reasoning | read_file, list_files, git_status, git_log | planning, project-management, estimation |
| `arquitecto` | Software Architect | Software Architect | reasoning | read_file, write_file, list_files, git_status | architecture, system-design, ddd, microservices |
| `tester` | QA Engineer | QA Engineer & Test Architect | code | read_file, write_file, list_files, run_python, git_status | testing, qa, automation, quality |

> ⚠️ **Nombres de tools**: el registry usa funciones concretas (`read_file`, `http_get`, `git_status`), NO categorías (`filesystem`, `http`, `git`). Pasar categorías hace que `get_available_tools()` las ignore silenciosamente (warning "Tool no encontrada").

---

## 🔍 Fichas Detalladas por Agente

### 1. Investigador Técnico Senior (`investigador`)

```python
# Configuración base (AGENT_TEMPLATES["investigador"])
role = "Investigador Técnico Senior"
goal = "Recopilar y validar hechos técnicos precisos sobre {tema}"
backstory = """
Eres un especialista en análisis técnico con 10+ años de experiencia.
No inventas datos; siempre estructuras hallazgos verificables y claros.
Usas herramientas para consultar fuentes reales: documentación oficial,
repositorios, APIs, papers técnicos. Citas tus fuentes siempre.
"""
model_key = "reasoning"
tools = []  # Se inyectan dinámicamente: read_file, list_files, http_get, git_status, git_log
verbose = True
allow_delegation = False
max_iter = 5
max_rpm = 10
tags = {"research", "analysis", "fact-checking"}
```

**Contrato de Salida (Task `investigar`)**:
```markdown
# Investigación: {tema}

## 1. Resumen Ejecutivo (3 líneas)
...

## 2. Componentes Clave
| Nombre | Descripción | Criticidad |
|--------|-------------|------------|

## 3. Riesgos Técnicos
- [Crítico] ...
- [Alto] ...
- [Medio] ...
- [Bajo] ...

## 4. Requisitos Funcionales y No Funcionales
...

## 5. Referencias/Fuentes Consultadas
- [URL] Descripción
```

**Herramientas Recomendadas**:
| Tool | Propósito |
|------|-----------|
| `read_file` / `list_files` | Leer docs locales, specs |
| `http_get` / `http_post` | Consultar APIs, docs online |
| `git_status` / `git_log` / `git_diff` | Historial, cambios recientes |

**Modelos Recomendados**:
- `reasoning` (llama3:8b) - Análisis profundo
- `fast` (llama3.2:3b) - Solo si tarea es clasificación/extracción simple

---

### 2. Arquitecto de Documentación (`redactor`)

```python
role = "Arquitecto de Documentación Técnica"
goal = "Transformar hallazgos técnicos en especificaciones accionables sobre {tema}"
backstory = """
Eres experto en redacción técnica y arquitectura de software.
Conviertes datos crudos en especificaciones limpias, ordenadas y listas
para implementar. Sigues estándares: RFC, ADR, OpenAPI, C4 model.
Estructuras: Resumen Ejecutivo, Arquitectura (Mermaid), APIs, BD, Deployment.
"""
model_key = "reasoning"
tools = []  # Se inyectan: read_file, write_file, list_files, git_status
tags = {"writing", "documentation", "architecture"}
```

**Contrato de Salida (Task `redactar_propuesta`)**:
```markdown
# Propuesta Técnica: {tema}

## 1. Resumen Ejecutivo
...

## 2. Arquitectura (Diagrama Mermaid C4)
```mermaid
C4Context
...
```

## 3. Stack Tecnológico
| Componente | Tecnología | Justificación |
|------------|------------|---------------|

## 4. Diseño de APIs (OpenAPI Spec)
```yaml
openapi: 3.0.0
...
```

## 5. Modelo de Datos (ERD Mermaid)
```mermaid
erDiagram
...
```

## 6. Plan de Despliegue (Docker/K8s)
...

## 7. Testing Strategy
...

## 8. Consideraciones de Seguridad
...

## 9. Próximos Pasos
...
```

---

### 3. Senior Code Reviewer & Architect (`revisor_codigo`)

```python
role = "Senior Code Reviewer & Architect"
goal = "Revisar calidad, seguridad y mantenibilidad del código generado sobre {tema}"
backstory = """
Eres un arquitecto de software con 15+ años de experiencia.
Detectas code smells, vulnerabilidades (OWASP Top 10), violaciones SOLID,
y propones refactors concretos con ejemplos de código.
Evalúas: clean code, patterns, testing, performance, security.
"""
model_key = "code"  # Requiere modelo especializado en código
tools = []  # read_file, list_files, run_command, git_diff
tags = {"code-review", "security", "architecture", "refactoring"}
```

**Contrato de Salida (Task `revisar_codigo`)**:
```markdown
# Revisión de Código: {tema}

## 1. Puntuación Global (1-10)
**Score: X/10**

## 2. Hallazgos por Categoría
### 🔴 Crítico
- [Archivo:línea] Descripción + Fix sugerido

### 🟠 Alto
...

### 🟡 Medio
...

### 🟢 Bajo
...

## 3. Código de Ejemplo para Fixes Críticos
```python
# Antes (problemático)
...

# Después (refactorizado)
...
```

## 4. Recomendaciones de Refactor
- Patrón sugerido: ...
- Justificación: ...
```

**Checklist de Revisión**:
- [ ] Principios SOLID
- [ ] Patrones de diseño apropiados
- [ ] Seguridad (OWASP Top 10)
- [ ] Performance (N+1 queries, memory leaks)
- [ ] Testing (coverage, edge cases)
- [ ] Documentación (docstrings, type hints)
- [ ] Manejo de errores (try/except, logging)

---

### 4. Technical Project Planner (`planificador`)

```python
role = "Technical Project Planner"
goal = "Crear planes de implementación detallados y accionables para {tema}"
backstory = """
Eres un Technical Program Manager especializado en proyectos de software.
Descompones objetivos complejos en tareas secuenciales y paralelas.
Identificas dependencias, riesgos, hitos, y estimaciones realistas.
Outputs: WBS, Gantt, resource allocation, risk register, definition of done.
"""
model_key = "reasoning"
tags = {"planning", "project-management", "estimation"}
```

**Contrato de Salida (Task `planificar`)**:
```markdown
# Plan de Implementación: {tema}

## 1. WBS Jerárquico
- Epic 1: ...
  - Story 1.1: ...
    - Task 1.1.1: ...

## 2. Cronograma (Gantt Mermaid)
```mermaid
gantt
    title Cronograma {tema}
    dateFormat YYYY-MM-DD
    section Epic 1
    Task 1.1    :a1, 2026-01-01, 5d
    ...
```

## 3. Estimaciones
| Tarea | Story Points | Responsable | Dependencias |
|-------|--------------|-------------|--------------|

## 4. Registro de Riesgos
| Riesgo | Probabilidad | Impacto | Mitigación |
|--------|--------------|---------|------------|

## 5. Definition of Done por Historia
- [ ] Code complete
- [ ] Tests passing
- [ ] Code review approved
- [ ] Deployed to staging

## 6. Métricas de Seguimiento
- Velocity target: X pts/sprint
- Burndown review: daily
```

---

### 5. Software Architect (`arquitecto`)

```python
role = "Software Architect"
goal = "Diseñar arquitectura de software robusta y escalable para {tema}"
backstory = """
Eres un Software Architect con experiencia en sistemas distribuidos,
microservicios, event-driven, cloud-native. Aplicas: C4, ADR, DDD,
Clean Architecture, Hexagonal. Decides: boundaries, contracts, data flow,
deployment topology, observability, resilience patterns.
"""
model_key = "reasoning"
tags = {"architecture", "system-design", "ddd", "microservices"}
```

**Contrato de Salida (Task `disenar_arquitectura`)**:
```markdown
# Arquitectura: {tema}

## 1. Contexto del Sistema (C4 Level 1)
```mermaid
C4Context
...
```

## 2. Contenedores (C4 Level 2)
```mermaid
C4Container
...
```

## 3. Componentes Clave (C4 Level 3)
```mermaid
C4Component
...
```

## 4. ADRs (Architecture Decision Records)
| ADR | Decisión | Contexto | Consecuencias |
|-----|----------|----------|---------------|

## 5. Bounded Contexts (DDD)
- Context 1: ...
- Context 2: ...

## 6. Contratos de APIs (OpenAPI)
```yaml
...
```

## 7. Modelo de Datos (ERD)
```mermaid
erDiagram
...
```

## 8. Deployment Topology
- Cloud/On-prem: ...
- K8s/Docker Compose: ...

## 9. Observability Stack
- Logs: Loki/ELK
- Metrics: Prometheus/Grafana
- Traces: Jaeger/Zipkin

## 10. Resilience Patterns
- Circuit Breaker: ...
- Retry: ...
- Bulkhead: ...
```

---

### 6. QA Engineer & Test Architect (`tester`)

```python
role = "QA Engineer & Test Architect"
goal = "Diseñar estrategia de testing completa y generar tests para {tema}"
backstory = """
Eres un Test Architect especializado en testing pyramid, contract testing,
property-based testing, mutation testing, chaos engineering.
Diseñas: unit, integration, e2e, performance, security, contract tests.
Tools: pytest, hypothesis, locust, pact, k6. Metrics: coverage, mutation score.
"""
model_key = "code"
tags = {"testing", "qa", "automation", "quality"}
```

**Contrato de Salida (Task `disenar_tests`)**:
```markdown
# Estrategia de Testing: {tema}

## 1. Testing Pyramid
```mermaid
graph TD
    A[E2E 10%] --> B[Integration 20%]
    B --> C[Unit 70%]
```

## 2. Unit Tests
- Estructura: `tests/unit/<module>/`
- Naming: `test_<funcion>_<escenario>_<esperado>`
- Coverage target: >85%
- Property-based: Hypothesis para invariants

## 3. Integration Tests
- Testcontainers para DB, Redis, Kafka
- Contract Testing: Pact (consumer-driven)
- Test data: Factories + fixtures

## 4. E2E Tests
- Tool: Playwright (web) / k6 (API)
- Critical paths: Login → Core Flow → Logout
- Flakiness < 1%

## 5. Performance Tests
- Tool: k6 / Locust
- SLIs: p95 < 200ms, error rate < 0.1%
- Soak test: 1h sustained load

## 6. Security Tests
- SAST: Bandit / Semgrep en CI
- DAST: OWASP ZAP en staging
- Dependency scanning: Dependabot / Trivy

## 7. Chaos Engineering
- Tool: Litmus / Gremlin
- Experiments: Pod kill, network latency, DB failover
- Blast radius: staging only

## 8. CI/CD Pipeline
```yaml
stages:
  - lint & typecheck
  - unit tests
  - integration tests
  - build & scan
  - e2e tests
  - deploy staging
  - smoke tests
  - deploy prod
```

## 9. Métricas de Calidad
| Métrica | Target | Actual |
|---------|--------|--------|
| Coverage | >85% | ... |
| Mutation Score | >70% | ... |
| Test Execution Time | <5 min | ... |
| Flakiness | <1% | ... |

## 10. Test Data Management
- Strategy: Synthetic + Anonymized production subset
- Refresh: Nightly for integration, per-run for unit
```

---

## ⚙️ Configuración Avanzada por Agente

### Override de Modelo por Agente
```python
# En FlowConfig o CrewBuilder
agent_models = {
    "investigador": "fast",        # Solo clasificación
    "redactor": "reasoning",       # Redacción compleja
    "revisor_codigo": "code",      # Requiere modelo código
    "planificador": "reasoning",
    "arquitecto": "reasoning",
    "tester": "code",
}
```

### Override de Tools por Agente
```python
agent_tools = {
    "investigador": ["read_file", "list_files", "http_get", "git_status", "git_log"],
    "redactor": ["read_file", "write_file", "list_files", "git_status"],
    "revisor_codigo": ["read_file", "list_files", "run_command", "git_diff"],
    # ... usar nombres exactos del TOOL_REGISTRY
}
```

### Inyección de MCP Tools
```python
# Automático via get_mcp_tools_for_agent(agent_role)
# Mapeo en mcp_tools.py:
role_to_mcp = {
    "Investigador Técnico Senior": ["filesystem", "http", "git"],
    "Senior Code Reviewer & Architect": ["filesystem", "git", "sqlite"],
    # ...
}
```

---

## 📝 Agentes personalizados en Markdown (`.md`)

Además de los templates built-in, el usuario puede crear agentes desde la UI
(**Agentes → nombre + contexto**). El LLM configurado (local o cloud) diseña el
rol y se guarda un archivo en `agents_custom/<slug>.md`:

```markdown
---
name: redactor-de-actas
display_name: Redactor de Actas
role: Secretario de reuniones
model: fast
tools: []
tags: [documentacion, reuniones]
version: '1.0'
auto_learn: true
interactions: 3
tasks_completed: 3
last_used: '2026-12-11T05:54:36+00:00'
last_channel: chat
---

# Goal
Convertir notas de reuniones en actas claras...

# Backstory
Eres un secretario de reuniones con experiencia...

# Operating Instructions
- Extrae decisiones, responsables y fechas.
- Propón próximos pasos accionables.

# Capacidades y conexiones
- Modelo base: fast
- Herramientas: ninguna
- Canales: chat local (historial persistido)

# Flujo de trabajo
- Recibe la tarea o pregunta del usuario.
- Aplica su rol, objetivos e instrucciones.
- Entrega una respuesta concreta y verificable.
- Registra el resultado en su bitácora para aprender.

# Conocimiento
- (aprendizajes consolidados)

# Bitácora
- 2026-12-11T05:54:36Z · chat [fast] · Tarea: «...» → Resultado: «...» (23.3s)
```

- **Chat**: el contenido del `.md` se usa como system prompt
  (`custom:<slug>`); el historial se guarda en `data/chats/`.
- **Perfil vivo**: cada respuesta exitosa actualiza `interactions`,
  `last_used`, `last_channel` y añade una entrada a `# Bitácora` (máx. 12).
  Con `auto_learn: true` (default), cada 5 interacciones se destila la
  bitácora en `# Conocimiento` con el LLM configurado. El botón
  **Consolidar** lo hace manualmente.
- **Edición**: el `.md` es editable desde la UI o con cualquier editor. El
  `role` del frontmatter define el rol del agente; las secciones del cuerpo
  definen su comportamiento. **Exportar .md** descarga el perfil completo.
- **Modelos**: el campo `model` referencia un slot (`fast`/`reasoning`/`code`)
  configurado en **Configuración**, por lo que el mismo agente puede usar
  Ollama local o un proveedor cloud sin cambiar el `.md`.
- **Tools de integración**: además de las 17 locales, el registry incluye
  `drive_list_files`, `drive_get_file`, `figma_get_file`,
  `figma_list_comments`, `canva_list_designs`, `canva_get_design`,
  `service_connections` y `service_request` (solo GET). Se activan añadiéndolas
  al frontmatter `tools` y marcando **Usar tools del perfil** al ejecutar el crew.
  Requieren configurar el token en **Servicios**.
- **Ejecución en crews**: desde **Agentes → Ejecutar tarea** se encola un
  `pipeline="custom_agent"` con `config.custom_agent_id`, `custom_model` y
  `custom_tools` (vacío = sin tools). El flujo construye un `Agent` CrewAI con
  el rol/objetivo/backstory del `.md` y una `Task` con la tarea indicada. Al
  terminar, el resultado se registra en `# Bitácora` con canal `crew`.
- **Fallback**: si el LLM falla, se genera una plantilla válida con las
  mismas secciones.
- **Pipeline multi-agente**: desde **Agentes → Pipeline multi-agente** se
  encadenan varios `.md` con `pipeline="custom_pipeline"` y una lista
  `config.custom_pipeline: [{agent_id, task, model, tools}]`. Cada tarea recibe
  como contexto las anteriores; al terminar se registra actividad en cada
  perfil. Los pipelines built-in (`standard`, `full`, etc.) siguen usando
  templates del sistema.
- **Llamadas directas `@`**: desde el chat se escribe `@` y se elige otro
  asistente. El mensaje se envía al mencionado con el contexto reciente del chat
  origen; no responde el agente actual. Funciona también escribiendo
  `@Nombre` o `@slug`. La llamada se guarda en ambos historiales y emite
  `agent.call.started/completed/failed`.

---

## 🔧 Crear Agente Personalizado

```python
# 1. Añadir template en AGENT_TEMPLATES (fabrica_agentes.py)
"mi_agente": AgentConfig(
    role="Mi Rol Personalizado",
    goal="Mi objetivo específico sobre {tema}",
    backstory="Mi historia y expertise...",
    model_key="reasoning",
    tools=[],
    name="mi_agente",
    description="Descripción para UI",
    tags={"mi-tag"},
)

# 2. Añadir factory function
def crear_mi_agente(herramientas=None, modelo="reasoning", **overrides):
    return _create_agent_from_template("mi_agente", herramientas, modelo, **overrides)

# 3. Registrar en AGENT_FACTORIES
AGENT_FACTORIES["mi_agente"] = crear_mi_agente

# 4. (Opcional) Registrar en AgentRegistry para UI
agent_registry.register_factory(
    key="mi_agente",
    name="Mi Agente",
    role="Mi Rol",
    description="...",
    factory=crear_mi_agente,
    default_tools=["filesystem"],
    tags={"custom"},
)
```

---

## 📊 Matriz de Capacidades

| Capacidad | Investigador | Redactor | Revisor | Planificador | Arquitecto | Tester |
|-----------|--------------|----------|---------|--------------|------------|--------|
| Research/Analysis | ★★★ | ★ | ★ | ★ | ★★ | ★ |
| Technical Writing | ★ | ★★★ | ★★ | ★ | ★★ | ★ |
| Code Review | ★ | ★ | ★★★ | ★ | ★★ | ★★ |
| Planning/Estimation | ★ | ★ | ★ | ★★★ | ★★ | ★ |
| System Design | ★ | ★★ | ★★ | ★ | ★★★ | ★ |
| Test Design | ★ | ★ | ★★ | ★ | ★★ | ★★★ |
| Security Audit | ★ | ★ | ★★★ | ★ | ★★ | ★★ |
| Documentation | ★★ | ★★★ | ★★ | ★★ | ★★ | ★★ |

**Leyenda**: ★ Básico, ★★ Intermedio, ★★★ Experto

---

## 🔗 Pipelines por Defecto

| Pipeline | Agentes Incluidos | Caso de Uso |
|----------|-------------------|-------------|
| `standard` | investigador → redactor → revisor_codigo | Documentación técnica estándar |
| `full` | investigador → arquitecto → redactor → planificador → tester → revisor_codigo | Proyecto enterprise completo |
| `research_only` | investigador | Solo investigación rápida |
| `code_review` | revisor_codigo | Solo revisión de código/arquitectura |
| `architecture` | investigador → arquitecto → redactor | Diseño + docs |

---

> **Actualizar**: Este documento debe sincronizarse con `src/agents/fabrica_agentes.py` tras cualquier cambio en templates.