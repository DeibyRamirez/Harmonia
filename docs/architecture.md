# Architecture.md - Arquitectura del Sistema

> **Nivel C4**: Context → Containers → Components → Code
> **Estándares**: ADR (Architecture Decision Records), DDD, Clean Architecture

---

## Actualización 2026-12-11: runtime completo

Los diagramas C4 de las secciones siguientes describen el **core original**
(CLI/API + CrewAI + Ollama). El sistema actual añade:

- **Proveedores cloud** además de Ollama: OpenAI, Anthropic, NVIDIA NIM,
  OpenCode Go y endpoints OpenAI-compatible (`src/config/llm_providers.py`).
- **Gestión de asistentes**: agentes built-in + agentes `.md` editables, perfil
  vivo (bitácora/conocimiento), creación asistida por LLM.
- **Comunicación entre agentes**: menciones `@` en el chat con contexto del
  chat origen y eventos `agent.call.*`; pipelines `custom_agent` y
  `custom_pipeline`. La ejecución es directa/secuencial; el MessageBus se usa
  para observabilidad y UI en vivo, no como RPC.
- **Integraciones**: MCP (stdio/HTTP/SSE), Drive/Figma/Canva/REST custom
  (tokens locales, solo lectura) y generación de imagen/vídeo compatible con
  OpenAI.
- **UI React** de 12 secciones servida en `/ui/`.
- **Escritorio**: `desktop.py` arranca Uvicorn en `127.0.0.1`, espera `/health`
  y abre WebView2 con pywebview. PyInstaller genera `dist/Harmonia/` con
  `data/`, `media/`, `logs/`, `outputs/` y `agents_custom/` junto al `.exe`.
  La marca usa `public/icono.png`, `public/banner.png` y `assets/app.ico`.
  Tauri se descartó por no tener Rust en el equipo.

```text
Harmonia.exe (PyInstaller bootloader)
├── Hilo principal: pywebview → WebView2 → http://127.0.0.1:PUERTO/ui/
└── Hilo daemon: Uvicorn/FastAPI
     ├── /agents, /crews, /pool, /schedules, /llm, /mcp, /connections
     ├── /ui/   → frontend/dist
     └── /media → media/
```

Ver también: `docs/desktop.md`, `SECURITY.md` y
`docs/audit-2026-12-11.md`.

---

## 🎯 System Context (C4 Level 1)

```mermaid
C4Context
title Sistema Multi-Agente Local - Contexto

Person(user, "Usuario / Desarrollador", "Define temas, revisa outputs, configura sistema")
System_Boundary(sistema, "Sistema Multi-Agente Local") {
    System(cli, "CLI (Typer)", "Interfaz de línea de comandos")
    System(api, "API Server (FastAPI)", "REST + WebSocket para UI/webhooks")
    System(crews, "Crew Orchestrator", "Coordina agentes, tareas, flujo")
    System(agents, "Agent Factory + Registry", "Crea y gestiona agentes")
    System(tasks, "Task Factory", "Define contratos de trabajo")
    System(tools, "Tools + MCP Client", "Capabilities: FS, Shell, HTTP, DB, Git, MCP")
    System(persistence, "Persistence (SQLite)", "Estado, memoria, historial, métricas")
    System(config, "Config (Pydantic Settings)", "Centraliza .env, valida, tipa")
}

System_Ext(ollama, "Ollama (Local LLM)", "Modelos: llama3, llama3.2, codellama, nomic-embed")
System_Ext(mcp, "MCP Servers", "Filesystem, Git, SQLite, HTTP, Docker via npx")

Rel(user, cli, "Ejecuta comandos")
Rel(user, api, "HTTP/WS")
Rel(cli, crews, "Orquesta")
Rel(api, crews, "Orquesta")
Rel(crews, agents, "Crea agentes")
Rel(crews, tasks, "Crea tareas")
Rel(agents, tools, "Inyecta tools")
Rel(tasks, agents, "Asigna responsable")
Rel(tools, mcp, "Descubre/ejecuta tools MCP")
Rel(crews, persistence, "Persiste estado")
Rel(config, ollama, "Conecta a modelos")
Rel(config, mcp, "Configura servers")
```

**Actores**:
- **Usuario/Desarrollador**: Define temas, configura, revisa outputs
- **Ollama**: Motor de inferencia local (llama3:8b, etc.)
- **MCP Servers**: Proveedores de tools externas (opcional)

---

## 📦 Containers (C4 Level 2)

```mermaid
C4Container
title Contenedores Principales

Container(cli, "CLI App", "Python/Typer", "Entry point interactivo")
Container(api, "API Server", "FastAPI/Uvicorn", "REST + WebSocket")
Container(orchestrator, "Crew Orchestrator", "CrewAI Flow", "Coordina agentes + tareas")
Container(agent_factory, "Agent Factory", "Factory Pattern", "Crea agentes configurables")
Container(agent_registry, "Agent Registry", "Singleton", "Registry + discovery dinámico")
Container(task_factory, "Task Factory", "Factory Pattern", "Contratos TaskSpec tipados")
Container(tools_local, "Local Tools", "@tool functions", "FS, Shell, HTTP, DB, Git")
Container(mcp_client, "MCP Client", "JSON-RPC stdio/HTTP/SSE", "Conecta servers MCP persistentes")
Container(mcp_tools, "MCP Tools Wrapper", "Dynamic @tool", "Genera tools CrewAI desde MCP")
Container(service_connections, "Service Connections", "Token local + httpx", "Drive/Figma/Canva/REST read-only")
Container(persistence, "Persistence Layer", "SQLAlchemy+SQLite", "Async, migraciones Alembic")
Container(config, "Config Manager", "Pydantic Settings", "Valida .env, tipa, cache")
Container(message_bus, "Message Bus", "Pub/Sub asyncio", "Eventos: crew.*, agent.*, tool.*")
Container(model_router, "Model Router", "Smart routing", "Selecciona modelo por tarea")

ContainerDb(sqlite, "SQLite DB", "Archivo local", "crews, agents, tools, events, memory")
Container_Ext(ollama, "Ollama Server", "HTTP localhost:11434", "Inferencia LLM local")
Container_Ext(mcp_servers, "MCP Servers", "stdio subprocess", "npx @modelcontextprotocol/*")
```

**Tecnologías por Contenedor**:
| Contenedor | Tech Stack | Puerto/Protocolo |
|------------|------------|------------------|
| CLI | Python 3.12, Typer, Rich | STDIN/STDOUT |
| API Server | FastAPI, Uvicorn, WebSockets | HTTP 8000, WS 8000/ws |
| Crew Orchestrator | CrewAI 0.80, Flow API | In-process |
| Agent/Task Factory | Python, Pydantic | In-process |
| Local Tools | Python, @tool decorator | In-process |
| MCP Client | asyncio, subprocess, httpx, JSON-RPC | stdio / HTTP / SSE |
| Persistence | SQLAlchemy 2.0, aiosqlite, Alembic | File `data/sistema_agentes.db` |
| Config | Pydantic Settings 2.3 | `.env` file |
| Message Bus | asyncio, in-memory | In-process |
| Model Router | Python, Enum-based | In-process |
| Ollama | Go, llama.cpp | HTTP 11434 |
| MCP Servers | Node.js (npx) | stdio |

---

## 🔧 Components (C4 Level 3) - Core Modules

```mermaid
C4Component
title Componentes Internos - src/

Component(config_settings, "Settings", "Pydantic BaseSettings", "Carga .env, valida, tipa, computed properties")
Component(config_llms, "LLMConfig", "Factory + LRU Cache", "Instancias LLM singleton por key (fast/reasoning/code/embedding)")
Component(config_router, "ModelRouter", "Smart routing", "Selecciona modelo por TaskType + Complexity + override")
Component(config_providers, "LLM Providers", "JSON runtime + LiteLLM", "Slots fast/reasoning/code/embedding, Ollama + cloud, keys enmascaradas")
Component(core_exceptions, "Exceptions", "Jerarquía tipada", "SistemaAgentesError → Config/Model/Tool/MCP/Persistence/Agent/Task/Crew")
Component(core_bus, "MessageBus", "Pub/Sub asyncio", "Singleton, sync+async handlers, history, topics constants")
Component(core_persistence, "PersistenceLayer", "SQLAlchemy Async", "Singleton, CRUD crews/agents/tools/events/memory, stats")
Component(agents_base, "BaseAgent + AgentConfig", "Dataclass + Composition", "Config inmutable, lazy Agent, tool mgmt")
Component(agents_factory, "FabricaAgentes", "Factory Functions", "crear_investigador/redactor/..., AGENT_TEMPLATES, AGENT_FACTORIES")
Component(agents_registry, "AgentRegistry", "Singleton", "Register factories, cache instances, discovery by tag/role")
Component(agents_custom, "Custom Agents (.md)", "Markdown + YAML frontmatter", "agents_custom/*.md, perfil vivo (bitácora/conocimiento), generación con LLM")
Component(core_chat_store, "ChatStore", "JSON + lock", "Historial por agente (200 mensajes máx.)")
Component(tasks_contracts, "TaskSpec + PipelineSpec", "Pydantic Models", "Contratos tipados, interpolación, orden topológico")
Component(tasks_factory, "FabricaTareas", "Factory Functions", "tarea_investigar/redactar/..., PIPELINES, _TASK_SPECS")
Component(tools_local, "Herramientas", "@tool functions", "FS, Shell, HTTP, DB, Git, Utils + TOOL_REGISTRY")
Component(tools_mcp_client, "MCPClient", "JSON-RPC stdio/HTTP/SSE", "Lifecycle persistente, handshake, tool discovery y calling")
Component(tools_mcp_tools, "MCPToolsWrapper", "Dynamic @tool", "Genera tools CrewAI desde specs MCP")
Component(services, "ServiceConnections", "JSON local + httpx", "Tokens enmascarados y tools Drive/Figma/Canva/REST")
Component(agent_bus, "AgentBus", "Llamadas directas + MessageBus", "Menciones @, contexto de chat y eventos agent.call.*")
Component(media_generation, "Media Generation", "httpx + adaptadores", "Imagen/vídeo, polling y guardado en data/media")
Component(markdown_ui, "Markdown UI", "react-markdown + GFM + KaTeX", "Respuestas legibles y bloques de media")
Component(crews_flow, "CrewFlow", "CrewAI Flow (manual)", "kickoff(): _inicializar → _ejecutar → _post_procesar (incluye pipeline custom_agent)")
Component(crews_builder, "CrewBuilder", "Builder Pattern", "Fluent API, presets, from_config JSON")
Component(api_main, "FastAPI App", "Lifespan + Routers", "Health, crews, agents, tasks, mcp, custom agents/chat, WS")
Component(api_ws, "WebSocket", "ConnectionManager", "Subscripción a topics, broadcast events")
```

---

## 🔄 Flujo de Datos Principal

### Ejecución de Crew (Secuencial)

```mermaid
sequenceDiagram
    participant User
    participant CLI/API
    participant CrewFlow
    participant AgentFactory
    participant TaskFactory
    participant CrewAI
    participant Ollama
    participant Persistence
    participant MessageBus

    User->>CLI/API: run "Tema" --pipeline standard
    CLI/API->>CrewFlow: ejecutar_flujo(tema, config)
    CrewFlow->>MessageBus: publish(crew.started)
    CrewFlow->>Persistence: save_execution(status=running)
    
    CrewFlow->>AgentFactory: crear_investigador(model=reasoning, tools=[...])
    CrewFlow->>AgentFactory: crear_redactor(model=reasoning, tools=[...])
    CrewFlow->>AgentFactory: crear_revisor_codigo(model=code, tools=[...])
    
    CrewFlow->>TaskFactory: tarea_investigar(investigador)
    CrewFlow->>TaskFactory: tarea_redactar_propuesta(redactor, context=t1)
    CrewFlow->>TaskFactory: tarea_revisar_codigo(revisor, context=t2)
    
    CrewFlow->>CrewAI: Crew(agents, tasks, Process.sequential).kickoff()
    
    loop Para cada agente
        CrewAI->>Ollama: LLM.call(prompt + tools)
        Ollama-->>CrewAI: Response
        CrewAI->>Tools: Ejecuta tool si needed
        Tools-->>CrewAI: Result
    end
    
    CrewAI-->>CrewFlow: Final result
    CrewFlow->>Persistence: save_execution(status=completed, result)
    CrewFlow->>MessageBus: publish(crew.completed)
    CrewFlow-->>CLI/API: Result + metrics
    CLI/API-->>User: Output + files in outputs/
```

---

## 🧠 Modelo de Datos (ERD)

```mermaid
erDiagram
    CREW_EXECUTION ||--o{ AGENT_EXECUTION : "has"
    CREW_EXECUTION ||--o{ SYSTEM_EVENT : "generates"
    AGENT_EXECUTION ||--o{ TOOL_EXECUTION : "uses"
    AGENT_MEMORY }|--|| AGENT_EXECUTION : "belongs to"

    CREW_EXECUTION {
        string id PK
        string crew_id UK
        text tema
        text config
        string status
        text result
        text error
        datetime started_at
        datetime completed_at
        int duration_seconds
    }
    AGENT_EXECUTION {
        string id PK
        string crew_execution_id FK
        string agent_name
        string agent_role
        text task_description
        string status
        text input_data
        text output_data
        text error
        datetime started_at
        datetime completed_at
        int duration_seconds
        int tokens_used
        string model_used
    }
    TOOL_EXECUTION {
        string id PK
        string agent_execution_id FK
        string tool_name
        string tool_type
        text input_params
        text output_result
        string status
        text error
        datetime executed_at
        int duration_ms
    }
    SYSTEM_EVENT {
        string id PK
        string topic
        text payload
        string source
        string correlation_id
        datetime created_at
    }
    AGENT_MEMORY {
        string id PK
        string agent_name
        string memory_key
        text memory_value
        text embedding
        datetime created_at
        datetime accessed_at
        int access_count
    }
```

---

## 🔐 Seguridad & Límites

| Capa | Medida |
|------|---------|
| **Tools Shell** | Allowlist comandos (`ls`, `cat`, `git`, `python`, `pytest`, `docker`), no `shell=True`, timeout 60-300s |
| **Filesystem** | Path traversal prevention (`_resolve_path` valida `is_relative_to(root)`), max file 10MB |
| **HTTP** | Timeout 30s, headers User-Agent, solo HTTP/HTTPS |
| **Database** | Solo `SELECT`, params parameterizados, palabras prohibidas (DROP, DELETE, etc.) |
| **MCP** | Subprocess aislado o HTTP/SSE, timeout configurable, secretos enmascarados, discovery al conectar |
| **Servicios externos** | Tokens locales, solo lectura, rutas relativas (sin URLs absolutas), timeout 30s |
| **Media** | Descarga/copia local, límite 200 MB, MIME validado, `/media` estático, polling de vídeo con timeout |
| **LLM** | `max_iter=3-5`, `max_rpm=5-10`, `allow_delegation=False`, timeouts por modelo |
| **Concurrency** | `max_rpm=10` global, `Process.sequential` (un agente a la vez) |

---

## 📈 Escalabilidad (Fase 2) ✅ IMPLEMENTADA

| Dimensión | Fase 1 | Fase 2 (actual) |
|-----------|--------|-----------------|
| **Crews Paralelos** | 1 (bloqueante) | N vía `CrewPool` (semáforo, default 2) |
| **Programación** | Manual | `CrewScheduler` (one-shot + recurrente) |
| **Métricas** | Logs | Prometheus `/metrics` + Histograms |
| **Concurrencia** | — | Cola de jobs + ThreadPoolExecutor |
| **RAM** | ~3-4GB/crew | Límite por `CREW_POOL_MAX_CONCURRENT` |

### Nuevos Módulos Fase 2

```
src/core/
├── crew_pool.py     # CrewPool (singleton): semáforo asyncio + ThreadPoolExecutor
│                    #   submit() → CrewJob, wait(), cancel(), stats()
├── scheduler.py     # CrewScheduler (singleton): heapq + polling loop
│                    #   schedule_in(), schedule_at(), interval_seconds
└── metrics.py       # MetricsCollector (singleton): Prometheus
                     #   Counter/Histogram/Gauge ← eventos MessageBus
```

**Flujo Pool/Scheduler**:
```mermaid
graph LR
    A[POST /pool/submit] --> B[CrewPool.submit]
    C[CrewScheduler._tick] --> B
    B --> D{Semáforo libre?}
    D -->|Sí| E[ThreadPool: ejecutar_flujo]
    D -->|No| F[Job en espera]
    E --> G[CrewJob completed/failed]
    G --> H[(Persistence SQLite)]
    E -.eventos.-> I[MessageBus]
    I -.subscribe.-> J[MetricsCollector → /metrics]
```

| Dimensión | Objetivo Fase 3 |
|-----------|------------------|
| **Persistencia** | PostgreSQL + read replicas |
| **Frontend** | React 19 + Vite servido en `/ui` (chat + panel) · Tauri para empaquetado |
| **Observabilidad** | Grafana dashboards + OpenTelemetry |

---

## 📋 ADRs (Architecture Decision Records)

| ADR | Título | Estado | Fecha |
|-----|--------|--------|-------|
| ADR-001 | Arquitectura Modular por Capas | ✅ Aceptada | 2026-12-10 |
| ADR-002 | Factory Pattern para Agentes/Tareas | ✅ Aceptada | 2026-12-10 |
| ADR-003 | Singleton para Servicios Transversales | ✅ Aceptada | 2026-12-10 |
| ADR-004 | CrewAI Flow Manual vs Decoradores | ✅ Aceptada | 2026-12-10 |
| ADR-005 | Multi-Modelo via ModelRouter | ✅ Aceptada | 2026-12-10 |
| ADR-006 | MCP Client Genérico | ✅ Aceptada | 2026-12-10 |
| ADR-007 | Persistencia SQLite + SQLAlchemy Async | ✅ Aceptada | 2026-12-10 |
| ADR-008 | Message Bus Pub/Sub Interno | ✅ Aceptada | 2026-12-10 |
| ADR-009 | CrewPool con PriorityQueue + Workers (RAM y prioridad) | ✅ Aceptada (Fase 2) | 2026-12-10 |
| ADR-010 | Scheduler In-Process: delay/intervalo/cron + retry backoff | ✅ Aceptada (Fase 2) | 2026-12-10 |
| ADR-011 | Métricas por Suscripción al MessageBus | ✅ Aceptada (Fase 2) | 2026-12-10 |
| ADR-012 | Logging JSON con correlation_id (ContextVar) | ✅ Aceptada (Fase 2) | 2026-12-10 |
| ADR-013 | Alembic async (aiosqlite) + soft delete/archivado | ✅ Aceptada (Fase 2) | 2026-12-10 |
| ADR-014 | Agentes personalizados como archivos Markdown (`.md`) | ✅ Aceptada (Fase 3) | 2026-12-11 |
| ADR-015 | Chat local persistido en JSON + LLM en threadpool | ✅ Aceptada (Fase 3) | 2026-12-11 |
| ADR-016 | Configuración runtime multi-proveedor LLM (Ollama + cloud) | ✅ Aceptada (Fase 3) | 2026-12-11 |
| ADR-017 | Perfil vivo `.md`: bitácora + consolidación de conocimiento | ✅ Aceptada (Fase 3) | 2026-12-11 |
| ADR-018 | Agentes `.md` como crews de 1 agente (`custom_agent`) | ✅ Aceptada (Fase 3) | 2026-12-11 |
| ADR-019 | Tema claro/oscuro/sistema con variables CSS | ✅ Reemplazada por ADR-023 | 2026-12-11 |

---

## 🔗 Referencias

- [C4 Model](https://c4model.com/)
- [ADR Template](https://github.com/joelparkerhenderson/architecture-decision-record)
- [DDD Strategic Design](https://martinfowler.com/bliki/DomainDrivenDesign.html)
- [Clean Architecture](https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture.html)

---

> **Mantenimiento**: Actualizar diagramas C4 tras cambios estructurales. Registrar nuevos ADRs en `docs/memory.md`.