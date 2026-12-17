# UI.md - Frontend Web de Harmonia (Fase 3)

> **Stack**: React 19 + TypeScript + Vite 6 · sin librerías de UI pesadas
> **Servido por**: FastAPI en `http://127.0.0.1:8000/ui/`
> **Escritorio**: la misma UI se carga en WebView2 con pywebview; ver `docs/desktop.md`.

---

## 🚀 Arranque rápido

```bash
# 1. API (sirve la UI compilada)
python main.py api

# 2. Abrir
# http://127.0.0.1:8000/ui/
```

Si no existe `frontend/dist`:

```bash
cd frontend
npm install
npm run build          # tsc --noEmit && vite build
```

### Desarrollo con hot-reload

```bash
# Terminal 1: API
python main.py api

# Terminal 2: Vite dev server (proxy /crews,/pool,... y /ws a :8000)
cd frontend
npm run dev
# http://localhost:5173/ui/
```

---

## 🖥️ Páginas

| Página | Funcionalidad |
|--------|---------------|
| **Chat** | Interfaz principal tipo asistente: mensajes con burbujas, historial persistente, selector de agente y desplegables de configuración (modelo/creatividad/longitud). Panel derecho con perfil, configuración, rutinas y vista del `.md` |
| **Dashboard** | Cards en vivo (crews/agentes activos, pool, scheduler), formulario de ejecución rápida, últimas ejecuciones, mini-feed WS |
| **Crews** | Historial con filtros, detalle en drawer (resultado, agentes, config), archivar (soft delete), formulario de ejecución |
| **Pool** | Stats (cola, concurrencia, por estado), jobs con prioridad, cancelar, detalle JSON |
| **Rutinas** | Crear delay/intervalo o **cron**, prioridad, reintentos + backoff, listar/cancelar programaciones |
| **Agentes** | Crear agentes desde **nombre + contexto**: la IA local redacta rol, goal, backstory e instrucciones y guarda un `.md` editable. Incluye lista de agentes, editor del `.md`, consolidación, exportación y **ejecución de tareas como crew de 1 agente** |
| **Tareas** | Pipelines (orden de agentes) y task specs (descripción, output esperado, timeout) |
| **Métricas** | Parseo de `/metrics` (Prometheus): tokens, crews, tools, MCP; filtro por métrica/labels |
| **MCP** | Runtime Node/npx, servidores stdio/HTTP/SSE, persistencia, inicio/parada, explorador de tools con schema y prueba real |
| **Servicios** | Conexiones con token para **Google Drive, Figma, Canva y API REST custom**; guardado enmascarado, prueba de conexión y lista de tools disponibles |
| **En vivo** | Feed completo WebSocket: `crew.*`, `task.*`, `agent.*`, `tool.*` con `correlation_id`, filtro y payload expandible |
| **Configuración** | **Conexiones de proveedores** (API key/base URL una vez por proveedor), slots LLM (`fast`/`reasoning`/`code`), modelo, temperatura, tokens y timeout. Incluye nombre visible, tema, prueba de conexión y guardado |

### Actividad y orden de asistentes

- El asistente seleccionado y el que está respondiendo suben al inicio de la
  lista lateral.
- Estados visuales: `escribiendo…`, `esperando respuesta…`, `terminó`, `error`.
- Las llamadas `@` actualizan el estado del origen y del destino vía eventos
  `agent.call.started/completed/failed`; el bloque de respuesta muestra el
  tiempo transcurrido.
- El backend rechaza una segunda llamada simultánea al mismo agente destino
  para evitar respuestas duplicadas o conversaciones bloqueadas.
- La memoria es **independiente por asistente** y se guarda en
  `data/chat_memory.db` (SQLite). Al cambiar de agente no se mezclan historiales.

### Chat de asistentes y agentes `.md`

- **Barra lateral**: lista de asistentes (personalizados `.md` y plantillas del sistema) con búsqueda. La navegación del sistema ya no ocupa la barra: se abre desde el **menú del perfil** (Usuario Local).
- **Chat**: burbujas usuario/agente, estado "pensando", sugerencias iniciales, Enter envía / Shift+Enter salto de línea.
- **Configuración del compositor**: modelo, creatividad (0.2/0.5/0.8) y longitud (900/2500/4096/8192 tokens) para chat; para modelos de imagen/vídeo cambia a tamaño/cantidad/duración. El selector muestra **Perfiles configurados + Ollama local + proveedores** con badge `[IMG]`/`[VIDEO]`, y la elección se recuerda por agente (`localStorage`).
- **Conexiones de proveedores**: en Configuración se guarda una sola vez la API key/base URL de OpenAI, Anthropic, NVIDIA, OpenCode y Custom; el catálogo del chat y los slots la reutilizan. Si un slot define su propia key, esa tiene prioridad.
- **Modelos razonadores y progreso**: si el modelo gasta el presupuesto en razonamiento interno y devuelve contenido vacío, el backend hace streaming y reintenta escalonadamente hasta 8192 tokens (con `reasoning_effort` bajo si el proveedor lo soporta). Mientras responde, la UI consulta `/agents/chat/progress/{agent_id}` cada 2 s y muestra “razonando / escribiendo / reintentando”, caracteres recibidos, tiempo y aviso si lleva varios segundos sin actividad; si supera `HARMONIA_STALL_SECONDS` la generación se cancela.
- **Menciones @**: escribe `@` en el compositor y aparece una lista de los demás asistentes. Al elegir uno se inserta su nombre, se muestra un chip de **llamada directa** y, al enviar, el mensaje no lo responde el agente actual: lo responde el mencionado con el contexto reciente del chat de origen y **su propio modelo/slot**. Su respuesta aparece como burbuja propia con la etiqueta “llamada directa” y se persiste en ambos historiales. También se puede escribir `@Nombre` o `@slug` a mano.
- **Panel del agente colapsable**: el botón circular en el borde izquierdo del panel lo oculta; queda una franja vertical de 46px con el avatar y un chevron para volver a abrirlo. El estado se recuerda en `localStorage`.
- **Avatares**: `react-avatar` genera iniciales deterministas (sin emojis) a partir del nombre, con color estable por agente. El perfil usa las iniciales del **nombre visible** configurable en Configuración → Perfil.
- **Markdown**: las respuestas del agente y las llamadas directas se renderizan con GFM (tablas, listas, tachado), código con resaltado/copiar, enlaces seguros, blockquotes, imágenes y fórmulas KaTeX. Los mensajes del usuario se mantienen como texto plano.
- **Imagen/vídeo**: si el modelo seleccionado es de imagen o vídeo, el compositor cambia a controles de tamaño/cantidad/duración y el resultado se muestra como `<img>` o `<video>` con descarga/lightbox. La media se sirve desde `/media/...`.
- **Menú del perfil**: al pulsar el bloque de usuario (abajo a la izquierda) se despliega un menú de 2 columnas con Dashboard, Crews, Pool, Rutinas, Agentes, Tareas, Métricas, MCP, Servicios, En vivo y Configuración. Se cierra con clic fuera o Escape.
- **Llamadas directas en el bus**: cada mención publica `agent.call.started` y `agent.call.completed`/`agent.call.failed`; el feed **En vivo** los muestra con el `call_id`.
- **Historial**: persistido en `data/chats/<agent_id>.json` (últimos 200 mensajes); sobrevive recargas y reinicios. Botón de nueva conversación lo borra.
- **Crear agente**: en **Agentes** → nombre + contexto → *Crear agente*. Con "Diseñar el rol con la IA local" activo, el LLM redacta el `.md` (≈30–60s con `fast`); si falla, se genera una plantilla válida. El documento queda en `agents_custom/<slug>.md` y es editable desde la misma página.
- **Formato `.md`**: frontmatter YAML (`name`, `display_name`, `role`, `model`, `tools`, `tags`, `version`, `auto_learn`, contadores) + secciones `# Goal`, `# Backstory`, `# Operating Instructions`, `# Capacidades y conexiones`, `# Flujo de trabajo`, `# Conocimiento`, `# Bitácora`. El chat usa ese contenido como system prompt.
- **Perfil vivo**: cada respuesta exitosa registra una entrada en `# Bitácora` (últimas 12), suma `interactions`/`tasks_completed` y actualiza `last_used`. Con `auto_learn: true`, cada 5 interacciones el LLM destila la bitácora en `# Conocimiento`; también se puede lanzar manualmente con **Consolidar**.
- **Exportar**: botón **Exportar .md** en el editor para descargar el perfil completo.
- **Ejecutar tarea (crew)**: en el editor del agente, escribe una tarea, elige modelo y pulsa **Ejecutar en pool**. Se crea un crew de 1 agente con su perfil `.md`; al terminar, el resultado se registra en su bitácora y se actualiza el editor.
- **Pipeline multi-agente**: en **Agentes → Pipeline multi-agente** añade pasos (agente + modelo + tarea). Cada paso recibe el contexto del anterior (`custom_pipeline`); al terminar se actualiza la bitácora de cada agente y el resultado se puede seguir en Pool.
- **Selector de tools**: el editor del `.md` incluye un desplegable con las 17 tools locales y las 8 de integración; al marcar/desmarcar se reescribe el frontmatter `tools`. Guarda el `.md` antes de ejecutar el crew.
- **Agentes de ejemplo**: el proyecto puede incluir asistentes de demostración en `agents_custom/`; se pueden eliminar desde la UI.

### Proveedores LLM (local + cloud)

- Página **Configuración** con un slot por tipo de modelo (`fast`, `reasoning`, `code`) y una sección de **Conexiones de proveedores** para guardar la API key una vez.
- Proveedores incluidos: **Ollama**, **OpenAI**, **Anthropic**, **NVIDIA NIM**, **OpenCode Go / compatible** y **Custom OpenAI-compatible** (LM Studio, vLLM, etc.).
- Guarda en `data/llm_config.json` y `data/llm_connections.json`; las claves nunca vuelven completas al navegador y también se pueden definir por entorno.
- **Probar conexión** hace una llamada mínima real y muestra latencia/respuesta.
- Los crews, la creación de agentes y el chat usan el modelo configurado para cada slot; el chat además permite elegir cualquier modelo del catálogo (`GET /llm/models`).

| Proveedor | Base URL | Modelo de ejemplo |
|---|---|---|
| **OpenCode Go** | `https://opencode.ai/inference/go/openai/v1` | `kimi-k3`, `deepseek-v4.1-flash`, `glm-5.3` |
| **OpenCode Console (pay-as-you-go)** | `https://opencode.ai/inference/openai/v1` | mismo `model-id` |
| **NVIDIA NIM** | `https://integrate.api.nvidia.com/v1` | `meta/llama-3.3-70b-instruct`, `nvidia/llama-3.3-nemotron-super-49b-v1.5` |

- En OpenCode usa el **model ID desnudo** (`kimi-k3`), no `opencode-go/kimi-k3`; el sistema añade el prefijo LiteLLM.
- OpenCode Go requiere `x-opencode-session`: el backend la envía automáticamente.
- La API key de OpenCode se crea en **Console → Account → Personal API keys**; la de NVIDIA en **build.nvidia.com**.
- Guarda y pulsa **Probar conexión** en el mismo slot.

### MCP Manager

- **Runtime**: muestra si Node.js y `npx` están disponibles y la ruta de `data/mcp_servers.json`.
- **Servidores**: crear/editar con transporte **stdio**, **Streamable HTTP** o **SSE**; comando+argumentos, URL, cabeceras, variables de entorno, timeout y auto-start.
- **Secretos**: las claves con `KEY/TOKEN/SECRET/AUTH` se muestran enmascaradas; al guardar sin cambiarlas se conservan.
- **Ciclo de vida**: iniciar, detener y reiniciar; el handshake envía `initialize` + `notifications/initialized` y descubre tools.
- **Tools**: filtro por servidor, schema JSON y **Probar tool** con argumentos JSON; el resultado se muestra en pantalla.
- **Persistencia**: `data/mcp_servers.json`; los servidores con `auto_start` se inician al arrancar la API, aunque `MCP_AUTO_START` sea `false` (los de `.env` siguen requiriendo esa variable).

### Servicios externos (Drive, Figma, Canva)

- **Conexiones**: guarda un token/API key por servicio; se almacena en `data/service_connections.json` y nunca se devuelve completo.
- **Drive**: `drive_list_files`, `drive_get_file` (scope `drive.readonly` o `drive.file`).
- **Figma**: `figma_get_file`, `figma_list_comments` (Personal Access Token en `X-Figma-Token`).
- **Canva**: `canva_list_designs`, `canva_get_design` (token OAuth2 de Connect API).
- **Custom**: `service_request` para GET a una API REST con bearer token.
- **Uso en agentes**: las tools aparecen en `/tools` y se activan añadiéndolas al frontmatter `tools` del `.md`; después marca **Usar tools del perfil** al ejecutar el crew.
- **Solo lectura**: las tools de integración no hacen escritura todavía. OAuth con refresco automático queda pendiente: pega un access token válido.

### Tema de referencia (oscuro único)

- El sistema usa únicamente el tema oscuro de `referencias/2.png`; se retiró el selector claro/oscuro/sistema.
- Paleta: fondo casi negro con rejilla sutil, sidebar de 292px, paneles `#11151b`, bordes `#252c36`, acento amarillo `#f5c51d` y teal.
- Tipografía local **Space Grotesk** + **JetBrains Mono** (empaquetadas con `@fontsource`), sin fuentes externas en runtime.
- El marco del chat tiene borde, radio 18px, sombra elevada y margen exterior; el rail derecho se muestra colapsado por defecto.
- El CSS usa variables semánticas para que tablas, formularios, MCP, Servicios y el resto de páginas compartan la misma identidad.


### Formulario de ejecución

- **Sin tools (recomendado para 3B en CPU)**: activado por defecto → evita loops ReAct del modelo pequeño.
- **Modelo**: fast / reasoning / code (override para todos los agentes del pipeline).
- **Usar MCP**: requiere Node.js para servidores stdio o una URL para servidores HTTP/SSE; configúralos en **MCP**.

### WebSocket

- Conexión global con **auto-reconexión** (2.5s).
- Suscribe a `"*"`; los eventos llegan con `topic`, `payload`, `correlation_id` (crew_id) y timestamp.
- Indicadores en el sidebar: estado API (health poll 20s) y WebSocket.

---

## 🏗️ Estructura

```
frontend/
├── package.json
├── vite.config.ts        # base=/ui/ + proxy dev a :8000 (incluye WS)
├── tsconfig.json
├── index.html
└── src/
    ├── main.tsx / App.tsx        # layout 2 columnas + nav hash + lista de asistentes
    ├── api.ts / types.ts         # cliente tipado (incluye agentes .md y chat)
    ├── useWebSocket.ts           # hook WS con reconexión
    ├── useLlmProfiles.ts         # slots LLM configurados (fast/reasoning/code)
    ├── theme.ts                  # fuerza el tema oscuro de referencia
    ├── icons.tsx                 # iconografía SVG propia
    ├── ui.tsx                    # Card, Pill, Avatar (react-avatar), format…
    ├── styles.css                # tema oscuro de referencias/2.png, responsive
    ├── components/RunCrewForm.tsx
    └── pages/                    # Chat, Dashboard, Crews, Pool, Schedules,
                                  # Agents, Tasks, MetricsPage, Live, Settings
```

**Datos generados**:
- `agents_custom/<slug>.md` → configuración y perfil vivo de agentes creados por el usuario.
- `data/chats/<agent_id>.json` → historial de conversaciones del chat.
- `data/llm_config.json` → slots/modelos de los agentes.
- `data/llm_connections.json` → API keys/base URL por proveedor (local).
- `data/mcp_servers.json` → servidores MCP registrados desde la UI.
- `data/service_connections.json` → tokens de Drive/Figma/Canva/REST (local).
- `data/media/` → imágenes/vídeos generados, servidos en `/media/...` (configurable con `MEDIA_DIR`).


**Producción**: FastAPI monta `frontend/dist` en `/ui` (StaticFiles html) y `/app` redirige.

---

## 📦 Empaquetado Tauri (pendiente de Rust)

Tauri requiere **Rust/Cargo** (no instalado en esta máquina). Pasos para cuando se instale:

```powershell
# 1. Instalar Rust
winget install Rustlang.Rustup
# reiniciar terminal

# 2. Añadir Tauri al frontend
cd frontend
npm install -D @tauri-apps/cli
npx tauri init
#   frontend dist: ../dist
#   dev url: http://localhost:5173/ui/

# 3. Configurar tauri.conf.json -> build.frontendDist = "../dist"
# 4. Compilar
npx tauri build
```

> Mientras no haya Rust, la UI web en `/ui` cubre el 100% de las funcionalidades
> (el backend ya está en local; Tauri solo aporta ventana nativa/empaquetado).

---

## 🎨 Diseño

- **Tema oscuro de referencia**: fondo casi negro con rejilla, sidebar de tarjetas con borde/elevación, acento amarillo y tipografía geométrica.
- **Dos columnas**: menú/asistentes a la izquierda, contenido a la derecha. La lista de asistentes ocupa todo el alto disponible; la navegación del sistema vive en el menú desplegable del perfil. En el chat, el panel de perfil/configuración/rutinas se muestra a la derecha y puede colapsarse a una franja de 44px.
- **Tema**: oscuro único; ya no hay selector de tema.
- **Avatares**: iniciales generadas con `react-avatar`, color determinista por nombre; sin emojis.
- **Chat**: burbujas oscuras para el usuario y claras para el agente, avatares pastel por rol, compositor redondeado con botón de envío circular.
- Componentes propios: cards, pills, tabs, drawer, tablas, chips, feed de eventos, avatares, mini-selects.
- Responsive: < 900px la barra lateral pasa a una fila superior; el panel del chat se vuelve overlay.
- Sin dependencias de UI externas salvo `react-avatar` para las iniciales (~98KB gzip).
