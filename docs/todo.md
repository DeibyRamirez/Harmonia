# TODO.md - Backlog del Proyecto

> **Metodología**: Kanban con priorización MoSCoW (Must/Should/Could/Won't)
> **Sprint actual**: Fase 1 ✅ · Fase 2 ✅ · Fase 3 en curso (chat + agentes `.md` vivos + proveedores cloud + crews + temas)

---

## 🎯 Sprint Actual: Fix Críticos (Semana 1) ✅ COMPLETADO

### Must Have - Bloqueantes
- [x] **BUG-001**: Fix event loop en `flujo_principal.py:_inicializar()` ✅
  - [x] Wrapper `_save_execution_sync()` con `asyncio.run()` + fallback
- [x] **BUG-002**: Fix Ollama health check en `llms.py` ✅
  - [x] `litellm.completion()` directo con `api_base`
- [x] **BUG-005**: Fix tests persistence (UNIQUE constraint) ✅
  - [x] `unique_crew_id()` + `cleanup_test_data()` por test
- [x] **BUG-006**: `ejecutar_flujo` recibía config como pipeline ✅
- [x] **BUG-007**: Typer 0.12.3 + Click 8.5.1 incompatibles ✅ (upgrade `typer>=0.16`)
- [x] **BUG-008**: Defaults de tools con nombres inexistentes ✅ (`read_file`, `http_get`...)
- [x] **BUG-009**: `herramientas=[]` ignorado ✅ (semántica explícita)
- [x] **BUG-010**: ChromaDB exigía API key con `memory=True` ✅ (default False)
- [x] **BUG-011**: Loop infinito ReAct con llama3.2:3b (Action Input entre comillas) ✅ parser tolerante
- [x] **BUG-012**: Scheduler UTC/local mezclado ✅ `_epoch_utc()`
- [x] **BUG-013**: `/crews/presets` 500 ✅
- [x] **BUG-014**: MCP auto-start en API ✅ gate `mcp_auto_start`
- [x] **BUG-015**: `@tool` pierde defaults (params required) ✅ rebuild de schemas
- [x] **BUG-016**: Respuestas grandes revientan contexto ✅ truncado HTTP/read_file

### Should Have - Importantes
- [x] **BUG-003**: Unicode Windows - Rich 15 + símbolos ASCII ✅
- [x] Descargar modelos especializados: `llama3.2:3b` ✅ descargado
- [x] Instalar Node.js (v26) + `npx` para MCP servers (opcional; MCP ya es opt-in)

### Validación End-to-End ✅ COMPLETADA (2026-12-10)
- [x] CLI `research_only` con llama3.2:3b ✅ 248.7s, resultado persistido
- [x] API + CrewPool `research_only` (sin tools) ✅ 245.4s; API responde durante el crew; WS con `correlation_id`
- [x] **Cron → crew `standard` (3 agentes)** ✅ cron disparó en 65s; completed en 1415.4s; 3 tareas/agentes en orden
- [x] Métricas reales: 2 crews, 11,630 tokens, 4 agent executions, duraciones
- [x] Soft delete vía API ✅ (DELETE→200, GET→404, excluida de listas)
- [x] Tools runtime reales: `http_get` descargó Wikipedia (8K truncados), filesystem/shell/sqlite testeados
- [ ] Pool con 2 crews concurrentes (stress opcional; concurrencia cubierta por tests unitarios)

> ⚠️ **Limitación conocida (llama3.2:3b)**: con tools activas el modelo falla intermitentemente el formato ReAct y puede tardar mucho. Mitigado con: parser tolerante, límite duro de intentos y `agent_tools=[]` para tareas conceptuales. Para uso intensivo con tools, usar `llama3:8b` o superior.

---

## 📦 Fase 2: Backend Avanzado (Semanas 2-3)

### Multi-Crew & Paralelismo
- [x] **MUST**: Crew pool manager (N crews con semáforo RAM) ✅ `core/crew_pool.py` + `/pool/*`
- [x] **MUST**: Scheduler de crews — delayed, intervalo, **cron 5 campos** y **retry con backoff exponencial** ✅ `core/scheduler.py`
- [x] **SHOULD**: Prioridad de crews (PriorityQueue: mayor = antes) ✅ `submit(priority=N)`, `/pool/submit`
- [ ] **COULD**: Resource quotas por crew (max_tokens, max_time, max_ram) — diferido a Fase 3 (limitación: Python no puede matar threads en ejecución)

### Métricas & Observabilidad
- [x] **MUST**: Prometheus metrics endpoint (`/metrics`) ✅ `core/metrics.py`
  - [x] `crews_total`, `crew_duration_seconds`, `agent_executions_total`, `agent_duration_seconds`, `crews_active`, `agents_active`
  - [x] `tools_calls_total`
  - [x] `llm_tokens_total` (hook `llm.tokens.used` desde CrewFlow.usage_metrics) ✅
  - [x] `mcp_calls_total` (evento `mcp.tool.called` desde MCPClient) ✅
- [x] **SHOULD**: Grafana dashboards predefinidos ✅ `deploy/observability/` (compose + dashboard 8 paneles)
- [x] **SHOULD**: Structured logging JSON con correlation_id ✅ `core/logging.py` + ContextVar en CrewFlow
- [ ] **COULD**: Distributed tracing (OpenTelemetry) — diferido a Fase 3

### Persistencia Avanzada
- [x] **SHOULD**: Migraciones Alembic versionadas ✅ `migrations/` (0001 initial + 0002 soft delete), CLI `db upgrade|revision|stamp|current`
- [x] **SHOULD**: Limpieza de ejecuciones huérfanas al arrancar ✅ `cleanup_stale_executions()`
- [x] **SHOULD**: Soft delete + archive de ejecuciones antiguas ✅ `delete_crew_execution()` + `archive_executions()` + CLI `db archive`
- [ ] **COULD**: Vector DB para memoria semántica (chromadb local) — diferido (requiere `nomic-embed-text`)

---

## 📦 Fase 3: Frontend React + escritorio — CORE COMPLETO

> **Decisión**: React + Vite + TS servido por FastAPI en `/ui`. El escritorio se
> empaqueta con **PyInstaller + pywebview/WebView2** (`desktop.py`), sin Rust.
> La app es portable: datos, media, logs y agentes viven junto al `.exe`.

### Core UI
- [x] **MUST**: Project setup: React 19 + Vite 6 + TypeScript ✅ (`frontend/`)
- [x] **MUST**: Chat estilo asistente + lista de agentes + configuración (modelo/creatividad/longitud) ✅
- [x] **SHOULD**: Menciones `@` con selector de asistentes, contexto entre chats y eventos `agent.call.*` ✅
- [x] **MUST**: Crear agentes desde contexto → `.md` generado por IA + editor ✅
- [x] **MUST**: Perfil vivo `.md`: bitácora, contadores, consolidación automática/manual, exportación ✅
- [x] **MUST**: Configuración de proveedores LLM (Ollama/OpenAI/Anthropic/NVIDIA/OpenCode/custom) + test ✅
- [x] **MUST**: Conexiones API por proveedor + catálogo de modelos en el chat (locales + cloud) ✅
- [x] **SHOULD**: Reintento automático para modelos razonadores que devuelven contenido vacío ✅
- [x] **MUST**: Tema oscuro único basado en `referencias/2.png` (se retiró el selector claro/oscuro) ✅
- [x] **MUST**: Rediseño global con sidebar 292px, marco elevado, composer y tipografías de referencia ✅
- [x] **MUST**: Render Markdown GFM + código + tablas + KaTeX en respuestas ✅
- [x] **MUST**: Soporte de respuestas de imagen/vídeo y modelos multimodales ✅ (adaptador OpenAI-compatible; endpoints configurables)
- [x] **SHOULD**: Navegación del sistema en menú de perfil + avatares de iniciales + panel de chat colapsable ✅
- [x] **MUST**: Dashboard principal: crews, estado, métricas tiempo real (WebSocket) ✅
- [~] **MUST**: Agent Builder Visual: formulario + `.md` editable ✅ | drag&drop canvas ⏳
- [~] **MUST**: Task Designer: visor de pipelines/specs ✅ | editor Monaco + variables ⏳
- [x] **SHOULD**: Agentes personalizados en crews (pipeline `custom_agent`, 1 agente) ✅
- [x] **MUST**: Pipeline multi-agente con varios `.md` (`custom_pipeline`) + editor de pasos en Agentes ✅
- [x] **MUST**: Monitor ejecución: feed WS, tokens, duraciones, resultados ✅
- [x] **EXTRA**: Pool con prioridad, Scheduler (cron/retry), soft delete, archivo de ejecuciones ✅
- [x] **MUST**: Empaquetado de escritorio con PyInstaller + pywebview (sin Rust) ✅
  - Launcher `desktop.py` (API local + ventana WebView2 + splash + cierre limpio)
  - `desktop.spec`, icono `assets/app.ico`, datos/media/logs junto al `.exe`
  - `build_desktop.ps1` (frontend + PyInstaller + ZIP), docs en `docs/desktop.md`
  - Tauri queda descartado para esta entrega (no hay Rust en la máquina)

### Marca Harmonia (2026-12-11)
- [x] Icono y banner en UI, splash, favicon y `.exe` ✅
- [x] Renombrar artefactos a `Harmonia.exe` / `Harmonia-0.1.0-win64.zip` ✅
- [x] README y docs con la identidad Harmonia · Sistema Agentes ✅

### UX de conversación (2026-12-11)
- [x] El agente activo sube al inicio del sidebar y muestra escribiendo/esperando/terminó/error ✅
- [x] Las llamadas `@` reflejan el estado de origen y destino en vivo ✅
- [x] Temporizador visible y bloqueo de llamadas duplicadas al mismo agente ✅
- [x] Markdown con espaciado compacto para respuestas ✅

### Memoria persistente (2026-12-11)
- [x] Historial SQLite local e independiente por agente (`data/chat_memory.db`) ✅
- [x] Migración automática de `data/chats/*.json` ✅
- [x] Resumen automático de conversaciones largas (modelo `fast`, con fallback local) ✅
- [x] El build conserva `data/`, `media/`, `logs/`, `outputs/` y `agents_custom/` ✅
- [x] Exportación manual de la conversación a `.md` ✅
- [x] Bloqueo de llamadas simultáneas al mismo agente ✅

### Llamadas directas y modelos locales (2026-12-12)
- [x] Timeout de 300 s diagnosticado: Ollama CPU a 2,3 t/s con prompt de 1586 tokens ✅
- [x] Perfil `reasoning` de la app empaquetada movido a opencode/deepseek-v4.1-flash ✅
- [x] Llamada directa real validada en 3,1 s (6k caracteres de contexto: 7,2 s) ✅
- [x] Límites locales en código: 900 tokens / 900 s y timeout desde el perfil ✅
- [x] Prompt de llamada directa: sin mensaje meta duplicado, aviso de enrutamiento y filtro de errores previos ✅
- [x] Destinos posteriores reciben los aportes exitosos de los anteriores ✅
- [ ] Recompilar el `.exe` para incluir límites y prompt nuevos (la app en ejecución ya usa cloud)

### Auditoría y preparación de repositorio (2026-12-11)
- [x] Endurecer CORS, host local por defecto, Origin de WebSocket y errores 500 ✅
- [x] Allowlist de shell valida rutas absolutas/relativas ✅
- [x] `README.md` reescrito para el producto actual (agentes, `@`, MCP, servicios, escritorio) ✅
- [x] `SECURITY.md` + `docs/audit-2026-12-11.md` ✅
- [x] CI GitHub Actions (tests + build UI) y `requirements-desktop.txt` separado ✅
- [x] 249 tests passing (1 integración excluida) ✅
- [ ] Revisar/sanitizar `agents_custom/*.md` antes de repo público
- [ ] Decidir destino de scripts legacy `configuracion.py`/`prueba_llm.py`
- [ ] Inicializar Git y verificar que `.env`/`data/` no se suban
- [ ] Regenerar ZIP de escritorio con los fixes de seguridad y revalidar
- [ ] Instalador/firma de código/auto-update (release formal)

### MCP Manager
- [x] **SHOULD**: UI para conectar/desconectar servers MCP, persistencia y runtime Node ✅
- [x] **SHOULD**: Explorador de tools descubiertas (filtro por servidor, schema y test call) ✅
- [x] **SHOULD**: Transportes stdio + Streamable HTTP + SSE, handshake `notifications/initialized` ✅
- [ ] **COULD**: Marketplace de servers MCP comunitarios

### Integraciones externas
- [x] **MUST**: Conexiones con token/API key para Drive, Figma, Canva y REST custom ✅
- [x] **MUST**: Tools de solo lectura (`drive_list_files`, `figma_get_file`, `canva_list_designs`, `service_request`) ✅
- [ ] **SHOULD**: OAuth2 con redirect local, refresh automático y botón “Conectar con…” (pendiente)
- [ ] **COULD**: Webhooks/eventos y escritura con confirmación humana

### Historia & Replay
- [x] **SHOULD**: Lista ejecuciones con filtros (status) + detalle por agente ✅
- [x] **SHOULD**: Detalle ejecución: agentes, duración, tokens, output, config ✅
- [ ] **COULD**: Re-ejecutar desde paso intermedio (checkpoint)
- [ ] **COULD**: Diff entre ejecuciones (comparar outputs)

---

## 🏗️ Arquitectura & Calidad (Continuo)

### Testing
- [ ] **MUST**: Tests integración crew real (mock Ollama o test container)
- [ ] **SHOULD**: Contract tests API (Pact / Schemathesis)
- [ ] **SHOULD**: Property-based tests para factories (Hypothesis)
- [ ] **COULD**: Chaos testing (fallo MCP, timeout Ollama, OOM)

### Seguridad & Hardening
- [ ] **MUST**: Sandbox tools shell (Docker / gVisor / firejail) — `run_python` aún no es sandbox
- [x] **MUST**: Path traversal prevention en filesystem + allowlist real en shell ✅ (auditoría 2026-12-11)
- [x] **MUST**: CORS restringido, host local por defecto, Origin de WebSocket y errores 500 genéricos ✅
- [ ] **SHOULD**: Rate limiting API (Token bucket)
- [ ] **SHOULD**: Auth JWT para API (opcional, solo si multi-user)

### Documentación Viva
- [x] **MUST**: OpenAPI spec auto-generada (`/openapi.json`) ✅ (FastAPI)
- [ ] **SHOULD**: Diagramas C4 auto-generados (Structurizr DSL)
- [ ] **COULD**: ADR log automático desde commits convencionales

---

## 📋 Backlog General (Ideas Futuras)

### Agentes Especializados
- [ ] `analista_requisitos` - User stories, acceptance criteria
- [ ] `devops_engineer` - CI/CD, infra as code, k8s manifests
- [ ] `security_auditor` - SAST, DAST, dependency scanning
- [ ] `data_engineer` - ETL, pipelines, data contracts

### Capabilities
- [ ] RAG sobre código base (embed + retrieve contexto)
- [ ] Auto-fix de código (lint + test + patch loop)
- [ ] Multi-language support (prompts i18n)
- [ ] Plugin system para tools/custom agents

### Integraciones
- [ ] GitHub/GitLab API (PR reviews automáticos)
- [ ] Jira/Linear (ticket → crew → PR)
- [ ] Slack/Discord notifications
- [ ] VS Code extension (agent panel)

---

## 📊 Métricas de Salud del Proyecto

| Métrica | Objetivo | Actual |
|---------|----------|--------|
| Test Suite | 100% passing | ✅ **249/249** (1 integración excluida) |
| Bugs Críticos Abiertos | 0 | ✅ 0 (BUG-001..031 resueltos) |
| Tiempo Build | <2 min (frontend) | ~1s Vite + `tsc` (~45s total); escritorio PyInstaller ~10-11 min |
| Tiempo Test Suite (unit) | <60s | ~19s (sin `-m integration`) |
| Docs Coverage | 100% APIs | ~95% (11 docs) |
| Fase 2 (MUST/SHOULD) | 100% | ✅ 100% (COULD diferidos a Fase 3) |
| Fase 3 Core UI | Chat + Config + WS + MCP + Servicios + Pipelines | ✅ 12 páginas React; agentes `.md`, proveedores cloud, MCP Manager, conexiones externas, `custom_pipeline` y escritorio PyInstaller (OAuth pendiente) |

---

## 🏷️ Etiquetas de Prioridad

| Etiqueta | Significado | SLA |
|----------|-------------|-----|
| `P0-CRITICAL` | Bloquea release / data loss | 4h |
| `P1-HIGH` | Funcionalidad principal rota | 24h |
| `P2-MEDIUM` | Degradación UX / performance | 1 semana |
| `P3-LOW` | Nice-to-have / tech debt | Next sprint |
| `WONTFIX` | No se hará (documentado) | - |

---

> **Nota**: Actualizar este archivo al inicio/fin de cada sesión de desarrollo. Marcar completados con ✅ y añadir nuevos items descubiertos.