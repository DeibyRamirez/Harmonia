# Memory.md - Memoria Persistente del Proyecto

> **Propósito**: Registro inmutable de decisiones arquitectónicas, estado del sistema, lecciones aprendidas y contexto para continuidad entre sesiones.

---

## 📅 Historial de Sesiones

| Fecha | Agente | Resumen | Decisiones Clave |
|-------|--------|---------|------------------|
| 2026-12-10 | Plan/Code | Fase 1 completada | Arquitectura modular, Factory Pattern, CrewAI Flow, SQLite persistence |
| 2026-12-10 | Code | **Fase 1 cerrada: 93/93 tests passing** | 6 bugs críticos corregidos (ver Bugs Resueltos), CLI funcional, tools reales inyectadas |
| 2026-12-10 | Code | **Fase 2: CrewPool + Scheduler + Prometheus** | 128/128 tests (sin integración), parser ReAct parcheado para llama3.2:3b |
| 2026-12-10 | Code | **E2E validado en CPU** | `research_only` con llama3.2:3b: completed en 248.7s; persistencia OK |
| 2026-12-10 | Code | **Fase 2 cerrada al 100% (MUST+SHOULD)** | Cron+retry, prioridad, tokens/MCP metrics, logging JSON, Alembic, soft delete, Grafana. **146/146 tests** |
| 2026-12-10 | Code | **Validación E2E Fase 2 COMPLETADA** | Pool 245s + **standard 1415s vía cron**; WS cid; 11.6K tokens metrics; soft delete; 158/158 tests. Bugs 017–024 corregidos (health bloqueante, FileSystemTool abstracta, ReAct infinito) |
| 2026-12-10 | Code | **Fase 3 iniciada: Web UI React** | React 19 + Vite 6 + TS servida en `/ui`; 8 páginas (dashboard, crews, pool, scheduler, agentes, tareas, métricas, live WS); Tauri pendiente de Rust |
| 2026-12-10 | Code | **UI validada con datos reales** | Screenshots Edge headless: dashboard (151 crews, scheduler activo), crews (standard 23m35s). Fixes: `/tasks/pipelines` y `/agents/types` 500; bus stop ya no borra suscripciones. **165/165 tests** |
| 2026-12-11 | Code | **Rediseño UI tipo referencia + agentes `.md` + chat** | Tema claro, 2 columnas, lista de asistentes, chat con configuración, panel de perfil/rutinas. Backend `/agents/custom` + `/agents/chat`; generación de `.md` con LLM (53.1s); chat real (29.9s); **180/180 tests** |
| 2026-12-11 | Code | **Perfil vivo + proveedores cloud** | `.md` se actualiza en cada respuesta (bitácora, contadores, consolidación cada 5); `/llm/config` con Ollama/OpenAI/Anthropic/NVIDIA/OpenCode/custom; UI Configuración; sidebar rebalanceado; **194/194 tests** |
| 2026-12-11 | Code | **Agentes `.md` en crews + tema oscuro** | Pipeline `custom_agent` (1 agente) con tools/modelo configurables y actualización del perfil; selector Claro/Oscuro/Sistema; validación real 88.8s; **197/197 tests** |
| 2026-12-11 | Code | **Navegación por perfil + avatares + panel colapsable** | Opciones del sistema movidas al menú de perfil; avatares de iniciales con `react-avatar`; panel derecho del chat colapsable con rail de 46px; **198/198 tests** |
| 2026-12-11 | Code | **Conexiones de proveedores + catálogo de modelos + fix respuesta vacía** | API keys por proveedor reutilizables; `/llm/models` con locales + 32 modelos OpenCode; selector por agente; reintento ante razonamiento que agota tokens; chat real 1,464 chars; **201/201 tests** |
| 2026-12-11 | Code | **MCP Manager + servicios externos** | UI MCP con persistencia, stdio/HTTP/SSE, tools y test call; conexiones Drive/Figma/Canva/custom con tokens enmascarados y 8 tools de solo lectura; pipelines multi-agente `.md`, menciones @, rediseño referencia 2.png, Markdown y media; **224/224 tests** |
| 2026-12-11 | Code | **Escritorio portable + auditoría de seguridad/repo** | PyInstaller + pywebview/WebView2, ZIP portable validado en otra ruta; hardening CORS/host/WebSocket/errores 500; README reescrito, SECURITY, CI y auditoría; **240/240 tests** |
| 2026-12-11 | Code | **Marca Harmonia · Sistema Agentes** | Icono/banner en UI, splash, favicon y `.exe`; artefactos `Harmonia.exe`/`Harmonia-0.1.0-win64.zip`; README y docs con la nueva identidad |
| 2026-12-11 | Code | **Fix tiktoken en escritorio** | PyInstaller no incluía `tiktoken_ext`; se añadió el namespace real + cache offline `cl100k_base` en `data/tiktoken`. Chat del `.exe` verificado 200 con Ollama |
| 2026-12-11 | Code | **Actividad de agentes y densidad Markdown** | El agente activo sube al inicio del sidebar con estados escribiendo/esperando/terminó/error; las menciones `@` reflejan origen y destino; bloqueo de llamadas duplicadas y temporizador visible. Markdown con espaciado más compacto |
| 2026-12-11 | Code | **Memoria persistente por agente** | Historial SQLite independiente por agente, migración automática de JSON, resumen de conversaciones largas y preservación de `data/` en cada build. Exportación `.md` de la conversación |
| 2026-12-12 | Code | **Timeout de llamadas `@` con Ollama CPU** | Causa: llama3.2:3b a 2,3 t/s en CPU + corte fijo de 300 s (1586 tokens de prompt, 445 generados). Se configuró `reasoning` en opencode/deepseek-v4.1-flash y se validó una llamada directa en 3,1 s. Código: local limitado a 900 tokens/900 s, timeout desde el perfil y error con ayuda |
| 2026-12-12 | Code | **Prompt de llamadas directas** | El destino recibía el mensaje meta del usuario y creía que él debía llamar a otros agentes. Ahora el contexto excluye el mensaje actual, el prompt aclara que la app ya enrutó la llamada, se filtran errores previos y los destinos ven los aportes exitosos anteriores. Probado con Cheiviz: respuesta sustantiva en 41,3 s |

---

## 🏗️ Decisiones Arquitectónicas (ADRs)

### ADR-001: Arquitectura Modular por Capas
**Fecha**: 2026-12-10
**Estado**: Aceptada
**Contexto**: Necesidad de separar responsabilidades para escalar agentes sin crear "archivo gigante".
**Decisión**: Arquitectura en 5 capas: Config → Core → Agents/Tasks/Tools → Crews → API/CLI
**Consecuencias**: 
- ✅ Bajo acoplamiento, alta cohesión
- ✅ Fácil testing unitario
- ⚠️ Más archivos iniciales

### ADR-002: Factory Pattern para Agentes y Tareas
**Fecha**: 2026-12-10
**Estado**: Aceptada
**Contexto**: Evitar instanciación prematura y permitir configuración dinámica.
**Decisión**: Funciones puras `crear_agente_X()` y `tarea_Y()` en `fabrica_agentes.py` / `fabrica_tareas.py`
**Consecuencias**:
- ✅ Lazy initialization, inyección de dependencias
- ✅ Fácil override de modelo/tools por agente
- ⚠️ Requiere registry para descubrimiento dinámico

### ADR-003: Singleton para Servicios Transversales
**Fecha**: 2026-12-10
**Estado**: Aceptada
**Contexto**: MessageBus, PersistenceLayer, AgentRegistry, LLMConfig necesitan estado global único.
**Decisión**: Implementación `__new__` + `_initialized` flag + LRU cache para LLMs
**Consecuencias**:
- ✅ Una sola instancia, cache LRU evita reconexiones
- ⚠️ Testing requiere `clear_cache()` / reset entre tests

### ADR-004: CrewAI Flow vs Process.Sequential
**Fecha**: 2026-12-10
**Estado**: Aceptada (parcial)
**Contexto**: Control de flujo declarativo vs imperativo.
**Decisión**: Clase `CrewFlow(Flow)` con métodos `_inicializar()`, `_ejecutar()`, `_post_procesar()` llamados secuencialmente en `kickoff()`
**Consecuencias**:
- ✅ Observabilidad integrada (message_bus events)
- ✅ Persistencia vía `_save_execution_sync()` con `asyncio.run()` + fallback (BUG-001 resuelto)
- ⚠️ `kickoff_async()` usa ThreadPoolExecutor con `.result()` (bloqueante; aceptable para CLI/FastAPI worker thread)

### ADR-005: Multi-Modelo via ModelRouter
**Fecha**: 2026-12-10
**Estado**: Aceptada
**Contexto**: Optimizar RAM/velocidad en Ryzen 5 3500U 16GB.
**Decisión**: 3 modelos configurables (fast/reasoning/code) + `ModelRouter` que selecciona según `TaskType` + `TaskComplexity`
**Consecuencias**:
- ✅ Modelo ligero (3B) para clasificación, pesado (8B) para razonamiento
- ⚠️ Actualmente todos apuntan a `llama3:8b` (falta descargar modelos especializados)

### ADR-006: MCP Client Genérico
**Fecha**: 2026-12-10
**Estado**: Aceptada
**Contexto**: Conectar tools externas sin acoplar a implementaciones específicas.
**Decisión**: Cliente MCP que descubre tools via JSON-RPC stdio y genera `@tool` dinámicas
**Consecuencias**:
- ✅ Descubrimiento automático, tools nativas CrewAI
- ✅ **Opt-in**: `use_mcp=False` por defecto; los crews funcionan 100% con tools locales
- ⚠️ Requiere `npx` + servidores MCP instalados (Node.js no presente en esta máquina)

### ADR-007: Agentes personalizados como archivos Markdown
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: El usuario quiere crear agentes dándoles un contexto; su rol y configuración deben ser inspeccionables y editables.
**Decisión**: Cada agente vive en `agents_custom/<slug>.md` con frontmatter YAML (`name`, `display_name`, `role`, `model`, `tools`, `tags`) + `# Goal`, `# Backstory`, `# Operating Instructions`. El LLM local genera el documento; plantilla determinista como fallback.
**Consecuencias**:
- ✅ Configuración legible/versionable sin tocar código Python
- ✅ Editable desde la UI; el chat usa el `.md` como system prompt
- ⚠️ Aún no se integran en pipelines de crews (requiere tarea/pipeline personalizada)

### ADR-008: Chat local persistido en JSON
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: La UI tipo asistente necesita historial entre recargas sin añadir otra tabla/migración.
**Decisión**: Persistir conversaciones en `data/chats/<agent_id>.json` (últimos 200 mensajes; últimos 16 al LLM), protegido con lock y escritura atómica. Endpoint `POST /agents/chat` ejecuta el LLM en `asyncio.to_thread`.
**Consecuencias**:
- ✅ Historial simple, local y sin dependencias
- ✅ Configuración por mensaje: modelo, temperatura y max_tokens
- ⚠️ No apto para múltiples procesos escribiendo la misma conversación (suficiente para uso local)

### ADR-009: Proveedores LLM runtime (local + cloud)
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: El usuario necesita usar Ollama local y APIs de pago (OpenAI, Anthropic, NVIDIA, OpenCode/OpenAI-compatible) sin tocar código.
**Decisión**: `src/config/llm_providers.py` gestiona slots (`fast/reasoning/code/embedding`) en `data/llm_config.json`; `LLMConfig` construye modelos LiteLLM/CrewAI con prefijo por proveedor, base URL y key. La UI `Configuración` permite editar, probar conexión y guardar; el cache se limpia al guardar.
**Consecuencias**:
- ✅ Mismo `.md`/pipeline funciona con local o cloud cambiando el slot
- ✅ Claves enmascaradas en la API; fallback a variables de entorno
- ⚠️ Los costes/latencia dependen del proveedor elegido

### ADR-010: Perfil vivo del agente en su `.md`
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: El `.md` exportable debe evolucionar con el uso: tareas, resultados, conocimiento y métricas.
**Decisión**: Cada respuesta exitosa actualiza el frontmatter (`interactions`, `tasks_completed`, `last_used`, `last_channel`) y añade una entrada a `# Bitácora` (máx. 12). Si `auto_learn: true`, cada 5 interacciones se consolida la bitácora en `# Conocimiento` (máx. 30 viñetas) con el LLM del agente; también hay consolidación manual y exportación `.md`.
**Consecuencias**:
- ✅ El perfil mejora y es auditable/exportable sin base de datos adicional
- ✅ La bitácora se actualiza aunque se desactive la consolidación IA
- ⚠️ La consolidación automática añade una llamada al LLM cada 5 interacciones (desactivable con `auto_learn: false`)
- ⚠️ La calidad del conocimiento depende del modelo configurado

### ADR-011: Agentes `.md` como crews de un solo agente
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: El usuario quiere asignar tareas a los agentes creados, no solo chatear con ellos.
**Decisión**: Nuevo pipeline `custom_agent` en `ejecutar_flujo`; `config.custom_agent_id` + `custom_model` + `custom_tools`. Se construye un `Agent` CrewAI desde el `.md` (rol, goal, backstory completo) y una `Task` con el tema. Se ejecuta a través del CrewPool existente (concurrencia, prioridad, persistencia, WS). Al completar/fallar se registra actividad en el `.md` (`channel=crew`).
**Consecuencias**:
- ✅ Reutiliza pool, scheduler, métricas, historial y WebSocket sin duplicar infraestructura
- ✅ Las tools del `.md` pueden activarse/desactivarse por ejecución
- ✅ El perfil vivo también aprende de tareas de crew
- ✅ Evolucionado a `custom_pipeline` para varios agentes (ver ADR-021)

### ADR-012: Tema claro/oscuro/sistema en el frontend
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: El usuario quiere alternar entre el tema claro de referencia y uno oscuro.
**Decisión**: Variables CSS semánticas (`--surface`, `--chat-bg`, `--bubble-*`, etc.) con bloque `[data-theme="dark"]`; `theme.ts` aplica el tema guardado en `localStorage` y escucha `prefers-color-scheme` en modo `system`. La página Configuración ofrece Claro/Oscuro/Sistema; `/ui/?theme=dark` permite previsualizar.
**Consecuencias**:
- ✅ Cambio instantáneo y persistente por navegador
- ✅ Sin parpadeo inicial (script inline en `index.html`)
- ⚠️ El tema es local al navegador (no se sincroniza entre equipos)

### ADR-013: Navegación del sistema en menú de perfil
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: La barra lateral debe priorizar los asistentes; las secciones del sistema (Dashboard, Crews, Pool, etc.) no necesitan estar siempre visibles.
**Decisión**: La lista de asistentes ocupa todo el espacio vertical. El bloque de usuario (Usuario Local) abre un menú desplegable de 2 columnas con las secciones del sistema, soporte de teclado (Escape), cierre por clic fuera y overlay. En móvil el menú se muestra como panel fijo.
**Consecuencias**:
- ✅ Más espacio para asistentes y navegación contextual
- ✅ Menú accesible desde el perfil en desktop y móvil
- ⚠️ Las secciones requieren un clic extra (perfil → sección)

### ADR-014: Avatares de iniciales con `react-avatar`
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: Los emojis no representan de forma consistente a personas/agentes y el usuario pidió iniciales.
**Decisión**: `react-avatar` genera iniciales deterministas (máx. 2 letras, ignorando artículos) y color estable por `seed`; se usa para el perfil y todos los agentes.
**Consecuencias**:
- ✅ Sin emojis, apariencia consistente y legible
- ✅ Colores deterministas por agente
- ⚠️ Nueva dependencia frontend (`react-avatar`)

### ADR-015: Panel del agente colapsable con rail
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: El panel derecho del chat ocupaba espacio incluso cuando el usuario quería más ancho para la conversación.
**Decisión**: Botón circular en el borde del panel para colapsarlo; queda un rail vertical de 46px con avatar, texto y chevron para expandirlo. El estado se persiste en `localStorage`.
**Consecuencias**:
- ✅ El chat aprovecha todo el ancho cuando el panel está cerrado
- ✅ Acceso rápido sin perder el contexto del agente
- ⚠️ En móvil el panel expandido sigue siendo un overlay

### ADR-016: Conexiones de proveedores + catálogo dinámico de modelos
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: El usuario quiere guardar la API key de cada proveedor una sola vez y elegir cualquier modelo (local o cloud) por agente en el chat.
**Decisión**: `data/llm_connections.json` guarda key/base URL por proveedor; `data/llm_config.json` mantiene slots. `GET /llm/models` agrega Ollama (`/api/tags`), modelos de proveedores (`/models`) y los slots. El chat persiste la selección por agente (`localStorage`) y el backend resuelve `slot:*` o `provider:model`.
**Consecuencias**:
- ✅ Una key por proveedor, reutilizable por cualquier slot/modelo
- ✅ El chat muestra locales y cloud agrupados; cada agente recuerda su modelo
- ⚠️ El catálogo cloud depende de que el proveedor exponga `/models` (si no, usa presets)
- ⚠️ Las claves siguen siendo locales al equipo

### ADR-017: Reintento por respuestas vacías de modelos razonadores
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: `deepseek-v4.1-flash` (OpenCode Go) consumió 900 tokens en `reasoning_content` y devolvió `content=""` con `finish_reason=length`.
**Decisión**: `_completion_text` detecta contenido vacío con razonamiento/`length`, reintenta con hasta 4096 tokens y, si sigue vacío, devuelve un error explicativo. El chat usa 2500 tokens por defecto y ofrece hasta 4096.
**Consecuencias**:
- ✅ La misma pregunta devuelve contenido en lugar de “respuesta vacía”
- ✅ Error accionable si el modelo es demasiado razonador
- ⚠️ El reintento puede duplicar la latencia/coste en casos extremos

### ADR-018: MCP Manager persistente con stdio + HTTP + SSE
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: La API MCP existía, pero sin UI, sin persistencia y con un handshake stdio frágil. Los servidores remotos de Figma/Canva suelen usar Streamable HTTP/SSE.
**Decisión**: Registrar servidores en `data/mcp_servers.json`, enmascarar secretos, implementar transporte stdio con lector en hilo, Streamable HTTP con `Mcp-Session-Id` y SSE legado. El handshake envía `initialize` + `notifications/initialized`; la UI permite iniciar/detener, explorar tools y probarlas.
**Consecuencias**:
- ✅ Servidores MCP creados desde la UI sobreviven reinicios
- ✅ Se pueden conectar servidores locales y remotos sin reiniciar la API
- ⚠️ SSE legado y HTTP remoto dependen del proveedor; el cliente no implementa OAuth para MCP
- ⚠️ Las tools MCP siguen reservadas a crews; el chat directo no ejecuta tools

### ADR-019: Conexiones externas con token local y tools de solo lectura
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: Drive/Figma/Canva requieren credenciales, pero implementar OAuth completo exige apps y redirects por proveedor.
**Decisión**: Guardar token/API key por servicio en `data/service_connections.json`, enmascararlo en la API y exponer tools de lectura (`drive_list_files`, `figma_get_file`, `canva_list_designs`, `service_request` solo GET). El usuario pega un access token vigente.
**Consecuencias**:
- ✅ Integraciones utilizables hoy sin montar OAuth
- ✅ Las tools aparecen en el catálogo y pueden añadirse al `.md`
- ⚠️ Los tokens OAuth caducan y deben renovarse manualmente
- ⚠️ Falta OAuth2 con redirect local, refresh y permisos por agente

### ADR-020: Herramientas de integración en el registry global
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: Los agentes `.md` solo podían usar tools locales; las conexiones externas necesitaban tools invocables por CrewAI.
**Decisión**: Registrar las tools de integración en `TOOL_REGISTRY`/`TOOL_FUNCTIONS` (categoría `integrations`) y reconstruir su schema con el fix de defaults. Se activan por agente añadiéndolas al frontmatter `tools` del `.md`.
**Consecuencias**:
- ✅ El catálogo `/tools` muestra 25 tools (17 locales + 8 integraciones)
- ✅ Se pueden combinar tools locales y externas en un crew
- ⚠️ Un agente con `service_request` puede consultar cualquier conexión habilitada; falta allowlist por agente

### ADR-021: Pipeline multi-agente con varios `.md`
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: Los crews de agentes `.md` solo permitían un agente; el usuario quiere flujos tipo analista → redactor → revisor manteniendo el perfil vivo de cada uno.
**Decisión**: Añadir `pipeline="custom_pipeline"` con `config.custom_pipeline` (lista ordenada de `{agent_id, task, model, tools}`). Se construyen Agent/Task CrewAI por paso, encadenando `context` con las tareas anteriores. La UI de Agentes permite añadir/reordenar pasos y ejecutar en el pool; al terminar se registra actividad en cada `.md`.
**Consecuencias**:
- ✅ Pipelines personalizados sin código y con contexto entre pasos
- ✅ Reutiliza pool, scheduler, métricas, WS e historial
- ✅ Cada `.md` conserva su modelo/tools y su bitácora
- ⚠️ Los roles duplicados comparten nombre en telemetría; la ejecución es secuencial
- ⚠️ Falta allowlist de tools por agente y validación de ciclos (no aplica al ser secuencial)

### ADR-022: Menciones @ y llamadas directas entre agentes
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: El usuario quiere llamar a otro asistente desde el chat y que reciba el contexto de lo hablado, usando el bus de eventos existente.
**Decisión**: El compositor detecta `@` y muestra los asistentes disponibles. Al enviar, `POST /agents/chat` recibe `mentions` y resuelve IDs/nombres/slugs. Si hay menciones, **solo responde el agente mencionado**; `agent_bus.call_agent_direct()` construye un prompt con los últimos 8 mensajes del chat origen, añade el historial reciente del destino, guarda la llamada y la respuesta en ambos historiales y publica `agent.call.started/completed/failed`. La respuesta se muestra en el chat origen como burbuja del agente destino con etiqueta “llamada directa”.
**Consecuencias**:
- ✅ Llamada directa real con contexto, sin duplicar la respuesta del agente actual
- ✅ Historial y perfil vivo del destino se actualizan (canal `mention`)
- ✅ El bus y la UI en vivo muestran las llamadas (`call_id`)
- ✅ Funciona con agentes custom y builtin
- ⚠️ La llamada es secuencial; varias menciones se ejecutan una tras otra
- ⚠️ El contexto se limita a los últimos 8 mensajes para no inflar el prompt local
- ⚠️ Los alias ambiguos (`@redactor` cuando existe custom y builtin) no se auto-resuelven; la UI envía el ID exacto

### ADR-023: Tema oscuro único basado en referencias/2.png
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: El usuario quiere que el sistema siga al pie de la letra la referencia visual `referencias/2.png` en todas las páginas.
**Decisión**: Sustituir la paleta y la geometría global por el tema oscuro de la referencia: sidebar de 292px, tarjetas con borde/elevación, marco de chat redondeado con sombra, acento amarillo, avatares teal, tipografía Space Grotesk + JetBrains Mono (empaquetadas con `@fontsource`) y rejilla sutil de fondo. Se elimina el selector claro/oscuro/sistema y se fuerza `data-theme="dark"`.
**Consecuencias**:
- ✅ Una sola identidad visual coherente en todas las páginas
- ✅ Sin dependencia de fuentes externas en runtime
- ⚠️ Ya no hay tema claro; un cambio futuro requiere una paleta clara nueva
- ⚠️ La referencia solo mostraba el chat; el resto de páginas se adaptó por extrapolación

### ADR-024: Markdown enriquecido en respuestas
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: Los modelos devolvían `**`, tablas y bloques de código como texto plano.
**Decisión**: `react-markdown` + `remark-gfm` + `remark-math`/`rehype-katex` + `rehype-highlight` + sanitización, con componentes propios para tablas, enlaces externos, copy de código, blockquotes e imágenes. Los mensajes del usuario se dejan como texto plano.
**Consecuencias**:
- ✅ Respuestas limpias y legibles, tablas/código/fórmulas renderizados
- ✅ Sin HTML arbitrario
- ⚠️ Añade ~130KB al bundle y CSS de KaTeX/highlight
- ⚠️ Mermaid se deja como bloque de código, no como diagrama

### ADR-025: Respuestas multimodales y almacenamiento local
**Fecha**: 2026-12-11
**Estado**: Aceptada
**Contexto**: Algunos modelos no son LLM y devuelven imágenes/vídeos; el chat solo manejaba `reply: str`.
**Decisión**: Añadir `content_blocks` a mensajes/respuestas, detectar modalidad por modelo (`chat/image/video/audio/embedding`), adaptadores OpenAI-compatible para `/images/generations` y `/videos` con polling, y guardar la media en `data/media/` servida por `/media/...`. El compositor cambia a controles de tamaño/cantidad/duración cuando el modelo es de media. `MEDIA_DIR` permite apuntar a `media/` en el futuro ejecutable.
**Consecuencias**:
- ✅ El chat acepta y muestra imágenes y vídeos con descarga/lightbox
- ✅ Las URLs temporales del proveedor no rompen la conversación al copiarse a local
- ✅ Funciona con cualquier endpoint OpenAI-compatible y endpoints configurables
- ⚠️ Los proveedores con API propietaria (Runway/Luma/etc.) requieren que su endpoint siga el contrato configurado o un adaptador específico
- ⚠️ Vídeos largos: la petición HTTP espera/polling con timeout de 300s; para producción conviene job queue/WebSocket

---

## ✅ Bugs Resueltos

| ID | Título | Severidad | Archivo | Fix Aplicado |
|----|--------|-----------|---------|--------------|
| BUG-001 | Event loop en `_inicializar()` | Crítico | `flujo_principal.py` | `_save_execution_sync()` con `asyncio.run()` + fallback |
| BUG-002 | Ollama health check | Alto | `llms.py` | `litellm.completion()` directo con `api_base` |
| BUG-003 | Unicode en Windows | Medio | `main.py` + Rich | Rich 15 + símbolos ASCII `[OK]/[ERROR]` |
| BUG-004 | MCP servers no arrancan | Alto | `mcp_client.py` | `use_mcp=False` por defecto; MCP es opt-in (requiere Node.js) |
| BUG-005 | Persistence UNIQUE constraint | Medio | `tests/test_persistence.py` | `unique_crew_id()` + `cleanup_test_data()` por test |
| BUG-006 | `ejecutar_flujo(tema, config)` pasaba dict como pipeline | Crítico | `main.py` | `ejecutar_flujo(tema, pipeline=pipeline, config=flow_config)` |
| BUG-007 | Typer 0.12.3 incompatible con Click 8.5.1 (CLI crasheaba) | Crítico | `pyproject.toml` | Upgrade `typer>=0.16` + `rich>=13.8`; flags `--mcp/--no-mcp` OK |
| BUG-008 | Tools default con nombres inexistentes (`filesystem`, `http`, `git`) | Alto | `flujo_principal.py`, `crew_builder.py`, `fabrica_agentes.py` | Mapeo a tools reales (`read_file`, `http_get`, `git_status`...) |
| BUG-009 | `herramientas=[]` se ignoraba (fallback a defaults) | Medio | `fabrica_agentes.py` | Semántica explícita: `[]` = sin tools, `None` = defaults |
| BUG-010 | Memoria ChromaDB requiere `CHROMA_OPENAI_API_KEY` | Alto | `flujo_principal.py`, `crew_builder.py` | `memory_enabled=False` por defecto |
| BUG-011 | **Loop infinito de tools**: llama3.2:3b emite `Action Input` entre comillas (`"{\"query\":...}"`), CrewAI 0.80 no decodifica double-encoded JSON → reintentos por horas | **Crítico** | `src/core/crewai_compat.py` | Monkeypatch de `ToolUsage._original_tool_calling` con parser tolerante (JSON, quoted, escaped, literal) |
| BUG-012 | Scheduler nunca disparaba en zona UTC-5 | Alto | `scheduler.py` | `datetime.utcnow()` + `.timestamp()` mezclaba UTC/local → `_epoch_utc()` fuerza tzinfo=UTC |
| BUG-013 | API `/crews/presets` devolvía 500 (faltaba campo `name`) | Medio | `routes/crews.py` | `CrewPresetResponse(name=name, **data)` |
| BUG-014 | API intentaba arrancar MCP servers en startup | Medio | `api/main.py` | Gate con `settings.mcp_auto_start` (default false) |
| BUG-015 | `@tool` de CrewAI 0.80 pierde defaults → **todos** los parámetros quedan required (`headers`, `timeout`...) | Alto | `herramientas.py` | `_apply_tool_schema_fixes()` reconstruye args_schema desde `inspect.signature` con defaults |
| BUG-016 | Respuestas HTTP/archivos enormes revientan contexto en CPU | Medio | `herramientas.py` | Truncado: HTTP 8K chars, read_file 50K chars con marcador |
| BUG-017 🔥 | **API congelada durante crews**: `/health` ejecutaba 3 llamadas LLM síncronas dentro del event loop (diagnosticado con `py-spy dump`) | **Crítico** | `api/main.py`, `config/llms.py` | `/health*` con `asyncio.to_thread` + health por `GET /api/tags` (sin generar) + dedupe + cache TTL 15s |
| BUG-018 | `/crews/run` y `/crews/custom` bloqueaban el loop esperando el crew | Alto | `routes/crews.py` | `await asyncio.to_thread(ejecutar_flujo, ...)` |
| BUG-019 | WebSocket no recibía eventos: `publish_sync` (worker thread) omitía handlers async del bus | Alto | `message_bus.py` | `bind_loop()` + `asyncio.run_coroutine_threadsafe` para despachar async desde threads |
| BUG-020 | loguru escribía a stderr redirigido (pipe lleno) bloqueando threads y el loop | Alto | `core/logging.py` | Sink a archivo rotativo SIEMPRE; consola solo si `stderr.isatty()` |
| BUG-021 | WS duplicaba cada evento (broadcast a topic + wildcard) | Bajo | `websocket.py` | Un solo broadcast (ya incluye suscriptores `"*"`) |
| BUG-022 🔥 | **Tools de archivos/shell rotas en runtime**: `FileSystemTool`/`ShellTool` abstractas sin `_run` → `read_file`, `list_files`, `write_file`, `run_command` fallaban siempre | **Crítico** | `herramientas.py` | `_run` helper en clases base (instantiable) + tests de ejecución real (`test_tools_runtime.py`) |
| BUG-023 | Tools decoradas son objetos `Tool` (no callables) y `git_*`/`run_python` las llamaban como función | Alto | `herramientas.py` | `.func(...)` en composición interna |
| BUG-024 | Métricas de agentes/tools nunca se alimentaban en runs reales | Medio | `herramientas.py`, `flujo_principal.py` | `ObservedTool` (publica tool.completed/error) + `Crew(task_callback=...)` (task/agent events) |
| BUG-026 | `/tasks/pipelines` 500 (faltaba `name` en el response model) | Medio | `routes/tasks.py` | `PipelineInfoResponse(name=name, **info)` |
| BUG-027 | `/agents/types` 500: `default_tools` devolvía objetos `BaseTool`, schema espera `List[str]` | Medio | `fabrica_agentes.py` | `[t.name for t in ...]` |
| BUG-028 | `MessageBus.stop()` borraba suscriptores → métricas/WS muertos tras un segundo arranque en el mismo proceso | Alto | `message_bus.py` | stop() preserva wiring; test de regresión |
| BUG-029 | Nombre de agente `.md` mostraba el slug y el matcher de emoji confundía substrings (`bi` en “ga**bi**nete”) | Bajo | `custom_agents.py`, `ui.tsx` | `display_name` en frontmatter + matching con límites de palabra |
| BUG-030 | Fechas ISO con zona (`+00:00`) mostraban `hace NaNd` en la UI | Bajo | `ui.tsx` | Parser detecta `Z` o `±hh:mm` antes de añadir `Z` |
| BUG-031 | Al cambiar de proveedor LLM se conservaba la `base_url` de Ollama | Medio | `llm_providers.py` | Si cambia el proveedor y no se envía URL, se usa el preset del nuevo proveedor |
| BUG-032 | “Respuesta vacía” con OpenCode Go: el modelo gastaba todo `max_tokens` en `reasoning_content` y dejaba `content=""` (`finish_reason=length`) | Alto | `custom_agents.py`, UI | Reintento automático hasta 4096 tokens; defaults 2500; mensaje accionable si persiste |
| BUG-033 | MCP stdio se bloqueaba/leía logs como respuestas; no enviaba `notifications/initialized` | Alto | `mcp_client.py` | Lector en hilo + cola + filtro JSON + handshake completo |
| BUG-034 | Servidores MCP/secretos se perdían al reiniciar y la API los devolvía en claro | Alto | `mcp_store.py`, `routes/mcp.py` | Persistencia `data/mcp_servers.json` + enmascarado y merge de secretos |

---

## 🧠 Lecciones Aprendidas

1. **CrewAI 0.80+ Flow API cambió**: Los decoradores `@start`, `@listen` no existen en esta versión. Implementación manual en `kickoff()` secuencial.
2. **Pydantic v2 + SQLAlchemy async**: Requiere `pydantic-core` compatible. Versión 2.18.4 forzada.
3. **Rich en Windows legacy**: `Console(legacy_windows=False)` evita errores cp1252 con emojis/braille.
4. **Typer + Click compatibility**: `typer==0.12.3` crashea con `click>=8.5` (`Secondary flag is not valid for non-boolean flag`). **Fix**: `typer>=0.16`. Los flags `--mcp/--no-mcp` y `--verbose/--quiet` funcionan nativamente.
5. **Tests async + SQLAlchemy**: `pytest-asyncio` 0.21 NO soporta fixtures async con `autouse` (AttributeError: 'FixtureDef' object has no attribute 'unittest'). **Fix**: helpers `async def cleanup_test_data()` llamados explícitamente en cada test.
6. **CrewAI memory=True**: Dispara ChromaDB que exige `CHROMA_OPENAI_API_KEY` incluso con Ollama. **Fix**: `memory=False` por defecto; memoria de largo plazo va por SQLite (`AgentMemory`).
7. **Nombres de tools**: El registry usa nombres concretos (`read_file`, `http_get`, `git_status`), NO categorías (`filesystem`, `http`, `git`). Los defaults deben usar nombres reales o los agentes quedan sin tools silenciosamente.
8. **CrewAI Crew es Pydantic**: No se puede hacer `crew.kickoff = Mock(...)`; freeze del modelo lo impide. **Fix**: `@patch("crewai.Crew.kickoff")` a nivel de clase.
9. **CrewAI 0.80 no tiene ToolCallingAgent**: solo ReAct (`CrewAgentExecutor`), aunque `llm.supports_function_calling()` devuelva True. Con modelos pequeños el formato ReAct es frágil. `src/core/crewai_compat.py` parchea el parser para aceptar Action Input double-encoded (comillas externas, escapes, literal Python).
10. **`datetime.utcnow().timestamp()` es una trampa**: interpreta naive como hora LOCAL. Si el sistema trabaja en UTC naive hay que usar `dt.replace(tzinfo=timezone.utc).timestamp()`. Esto causó BUG-012 (jobs 5h en el futuro).
11. **pytest-asyncio 0.21 + pytest 8**: fixtures async fallan (`FixtureDef.unittest`). Usar helpers async explícitos o crear el objeto en el propio test async.
12. **`@tool` de CrewAI 0.80 ignora defaults del signature**: `create_model` solo con `__annotations__` → todos required. Si una tool tiene parámetros opcionales hay que reconstruir el `args_schema` (ver `_apply_tool_schema_fixes`). Un modelo 3B jamás rellenará `headers`/`timeout` de un `http_get`, y la tool fallará aunque la URL sea correcta.
13. **Contexto = velocidad en CPU**: cada token extra de prompt se procesa lento. Truncar respuestas de tools (HTML, archivos) es obligatorio para agentes locales.
14. **Loguru `patcher` va en `logger.configure()`** (no en `logger.add()`); permite inyectar `correlation_id` en todos los records sin `bind()` por llamada.
15. **Cron sin dependencias**: parser propio de 5 campos con `next_cron_time()` por saltos (mes/día/hora) es suficiente y testeable; no hace falta APScheduler.
16. **Programación sin solapamiento en CPU**: el siguiente run (interval/cron) se agenda al **completar** el actual, no al dispararlo.
17. **Diagnóstico de event loop bloqueado**: `pip install py-spy; py-spy dump --pid <pid>` muestra el MainThread exacto. Fue clave para detectar `/health` → litellm bloqueando uvicorn.
18. **Regla FastAPI**: ningún `async def` debe ejecutar código bloqueante (LLM, subprocess, HTTP síncrono, CrewAI) — siempre `asyncio.to_thread`.
19. **CrewAI 0.80 `_invoke_loop` recursa en OutputParserException sin incrementar `iterations`** → `max_iter` no protege contra loops de formato. Parche en `crewai_compat.py` con límite duro (`max_iter + 2` intentos).
20. **Tools decoradas con `@tool` son objetos `Tool`**: no son callables; en composición interna usar `.func(...)`, y para invocarlas `.run(...)`. Los tests deben **ejecutar** las tools, no solo validar schemas.

---

## 📦 Estado de Modelos Ollama

| Modelo | Tamaño | Estado | Uso Previsto |
|--------|--------|--------|--------------|
| `llama3.2:3b` | ~2 GB | ✅ Descargado | Fast/Reasoning/Code (actual, todos apuntan aquí) |
| `llama3:latest` | 4.7 GB | ✅ Descargado | Backup reasoning |
| `codellama:7b` | ~3.8 GB | ❌ No descargado | Code (futuro) |
| `nomic-embed-text` | ~274 MB | ❌ No descargado | Embeddings (futuro) |

**Comando para descargar**:
```bash
ollama pull codellama:7b
ollama pull nomic-embed-text
```

---

## 🔄 Próximos Pasos (Fase 3)

1. ~~Fix BUG-001..016~~ ✅ **Completado — 146/146 tests passing**
2. ~~Fase 2 completa (MUST+SHOULD)~~ ✅ **Cerrada**:
   - CrewPool con prioridad (PriorityQueue) + workers
   - Scheduler: delay, intervalo, **cron 5 campos**, **retry con backoff exponencial**
   - Métricas: crews, agentes, tools, **tokens LLM**, **MCP calls**
   - Logging JSON con `correlation_id` (`core/logging.py`)
   - Alembic (0001 initial + 0002 soft delete) + CLI `db upgrade|revision|stamp|current`
   - Soft delete + archivado JSONL (`db archive --days N`)
   - Observabilidad: `deploy/observability/` (Prometheus + Grafana + dashboard)
3. ~~E2E validado~~ ✅ `research_only`: 248.7s CLI | 245.4s API pool; **`standard` vía cron: 1415.4s** (3 agentes en orden)
4. **Diferidos de Fase 2 (COULD)**: resource quotas por crew (limitación: Python no mata threads), OpenTelemetry, Vector DB (requiere `nomic-embed-text`)
5. ⚠️ **Mejorar fiabilidad de tools con 3B**: usar `llama3:8b` para flujos con tools, o `agent_tools=[]` para tareas conceptuales (ya mitigado con límite duro ReAct)
6. ~~UI Web (Fase 3)~~ ✅ **React/Vite servida en `/ui`** (12 páginas + WS, chat con agentes `.md`, Configuración, MCP y Servicios). Pipelines `custom_agent` (1 agente) y `custom_pipeline` (varios `.md` encadenados) operativos
7. ~~Proveedores cloud~~ ✅ **Ollama + OpenAI/Anthropic/NVIDIA/OpenCode/custom** con configuración runtime y prueba de conexión
8. ~~Perfil vivo `.md`~~ ✅ bitácora + contadores en cada respuesta, consolidación IA cada 5 y manual, exportación
8b. ~~Tema visual~~ ✅ tema oscuro único basado en `referencias/2.png`; selector de tema retirado
9. **Tauri**: instalar Rust (`winget install Rustlang.Rustup`) y empaquetar la UI existente (`docs/ui.md`)
10. **Descargar modelos especializados** (`codellama:7b`, `nomic-embed-text`)
11. ~~UI MCP Manager~~ ✅ conectar/arrancar/parar, persistencia, explorar tools y test call. Node.js 26 ya instalado
12. **Agent Builder drag&drop / Task Designer Monaco** (la creación actual es por contexto + formulario)
13. **OAuth2 para servicios externos**: redirect local, refresh automático y botón “Conectar con Google/Figma/Canva”
14. **Allowlist de tools por agente** (hoy `service_request` puede usar cualquier conexión habilitada)
15. **Tests de integración MCP reales** con servidores Node (hoy se usan servidores falsos locales)