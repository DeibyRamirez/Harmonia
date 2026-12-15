# Harmonia

**Harmonia · Sistema Agentes** — plataforma local-first para crear, gestionar y orquestar agentes/asistentes que colaboran entre sí y se conectan a herramientas, servidores MCP y servicios externos.

**Harmonia** representa trabajo en equipo, construcción ordenada, liberación y comunicación.

La app combina un backend **Python/FastAPI**, una UI **React/Vite** y una capa de escritorio **pywebview + WebView2 + PyInstaller**. Funciona con **Ollama local** y, opcionalmente, con proveedores cloud (OpenAI, Anthropic, NVIDIA NIM, OpenCode o cualquier endpoint OpenAI-compatible).

![Harmonia · Sistema Agentes](public/banner.png)

![Vista de la app de escritorio](docs/desktop-preview.png)

> **Estado:** `v0.1.0` (alpha funcional). Validado en Windows 11: **249 tests**, arranque de escritorio en 3.5–6 s, cierre en 2.3–2.5 s y paquete portable probado desde otra carpeta. Ver [`docs/audit-2026-12-11.md`](docs/audit-2026-12-11.md).

---

## ¿Qué permite hacer?

| Capacidad | Qué incluye |
|---|---|
| **Gestión de asistentes** | 6 agentes built-in + agentes personalizados en Markdown (`.md`) con rol, objetivo, instrucciones, tools y modelo. |
| **Perfil vivo** | Cada agente guarda bitácora, interacciones, conocimiento consolidado y actividad reciente en su `.md`. |
| **Comunicación entre agentes** | Menciones `@` desde el chat con contexto del chat origen, llamadas directas, eventos `agent.call.*`, indicador de progreso y bloqueo de llamadas duplicadas al mismo agente. |
| **Actividad en vivo** | El asistente con el que hablas sube al inicio de la lista y muestra `escribiendo…`, `esperando respuesta…`, `terminó` o `error`; lo mismo para los agentes llamados con `@`. |
| **Memoria por agente** | Historial SQLite local e independiente por asistente, migración automática de JSON antiguos, resumen de conversaciones largas, persistencia al reiniciar y exportación de la conversación a `.md`. |
| **Pipelines multi-agente** | Pipeline `custom_pipeline` que encadena varios `.md` pasando el resultado anterior como contexto; crews built-in de 1–6 agentes. |
| **Orquestación** | CrewPool con prioridad y límite de concurrencia, scheduler one-shot/intervalo/cron/retry, ejecuciones asíncronas y WebSocket. |
| **Tools** | Filesystem, shell, HTTP, SQLite, git, utilidades y tools de integración; ejecución con allowlist, timeout y límites de lectura. |
| **MCP** | Servidores stdio, Streamable HTTP y SSE; descubrimiento de tools, test call y persistencia. |
| **Servicios externos** | Google Drive, Figma, Canva y REST custom con token local; tools de solo lectura. |
| **Modelos** | Ollama local + OpenAI, Anthropic, NVIDIA NIM, OpenCode Go y endpoints custom compatibles con OpenAI. Catálogo por modalidad (chat/imagen/vídeo/audio/embedding). |
| **Multimodal** | Respuestas de imagen y vídeo con guardado local en `media/`, polling de jobs y render `<img>/<video>` en el chat. |
| **UI** | 12 secciones: Chat, Dashboard, Crews, Pool, Rutinas, Agentes, Tareas, Métricas, MCP, Servicios, En vivo y Configuración. Tema oscuro, Markdown GFM, tablas, código, KaTeX y enlaces seguros. |
| **Observabilidad** | `/metrics` Prometheus, dashboards Grafana, logs estructurados con `correlation_id` y feed WebSocket. |
| **Escritorio** | Ventana nativa WebView2, splash, datos portables y ZIP sin instalación. También API/CLI para servidor. |

**No es un enjambre autónomo:** la comunicación es explícita (mención, pipeline o crew) y secuencial por defecto para no saturar la CPU local. El bus de eventos se usa para observabilidad y para la UI en vivo, no como RPC entre agentes.

---

## Arquitectura

```mermaid
flowchart LR
    U[Usuario] --> UI[React UI / WebView2]
    UI -->|HTTP + WebSocket| API[FastAPI / Uvicorn]
    API --> DB[(SQLite)]
    API --> MEDIA[(media/)]
    API --> AG[Gestor de agentes]
    AG --> LLM[Ollama / OpenAI / Anthropic / NVIDIA / OpenCode / custom]
    AG --> TOOLS[Tools locales]
    TOOLS --> MCP[Servidores MCP]
    TOOLS --> SVC[Drive / Figma / Canva / REST]
    API --> CR[ Crews / Pool / Scheduler]
```

```text
Harmonia.exe (bootloader de PyInstaller)
├── Hilo principal: pywebview → WebView2 → http://127.0.0.1:PUERTO/ui/
└── Hilo daemon: Uvicorn/FastAPI
     ├── /health, /agents, /agents/chat, /agents/custom
     ├── /crews, /pool, /schedules, /llm, /mcp, /connections
     ├── /ui/   → frontend/dist
     └── /media → media/
```

La UI no llama funciones Python directamente: habla con la API local por HTTP y
WebSocket. Esto permite desarrollarla con Vite, servirla desde FastAPI o
empaquetarla en una ventana nativa sin cambiar el backend.

### Cómo viaja un mensaje

1. El usuario escribe en el chat de un asistente.
2. Si hay una mención `@`, el backend resuelve el agente destino, arma un
   contexto con los últimos mensajes del chat origen y lo llama directamente.
3. La llamada y la respuesta se guardan en ambos historiales; cada perfil
   actualiza su bitácora.
4. Se publican eventos `agent.call.started/completed/failed`, `agent.*`,
   `task.*`, `tool.*` y `mcp.*` en el MessageBus; la UI en vivo los muestra.
5. En un pipeline `custom_pipeline`, cada paso recibe como contexto el
   resultado de los pasos anteriores.

---

## Inicio rápido (servidor + UI)

### Requisitos

- **Python 3.12+**
- **Node 18+** (recomendado 22) para compilar la UI
- **Ollama** (opcional pero recomendado para uso 100% local)
- Windows 10/11 para el `.exe`; el backend también corre en macOS/Linux

### Instalación

```powershell
# 1. Entorno virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Dependencias del backend
python -m pip install --upgrade pip
pip install -r requirements.txt

# 3. Configuración (opcional; los defaults funcionan con Ollama local)
Copy-Item .env.example .env

# 4. UI compilada
cd frontend
npm ci
npm run build
cd ..
```

### Arrancar

```powershell
python main.py api --port 8000
```

Abre **http://127.0.0.1:8000/ui/**.

> La API escucha en `127.0.0.1` por defecto. Usa `--host 0.0.0.0` solo para
> LAN/Docker y sabiendo que **no hay autenticación**.

### Ollama local

```powershell
ollama serve
ollama pull llama3.2:3b
ollama pull llama3:8b
```

En la UI: **Configuración → Modelos** asigna proveedor/modelo a los slots
`fast`, `reasoning`, `code` y `embedding`. Para proveedores cloud, pega la API
key en **Configuración → Conexiones de proveedores**.

### Desarrollo con hot-reload

```powershell
# Terminal 1
python main.py api --port 8000

# Terminal 2
cd frontend
npm run dev
# http://localhost:5173/ui/
```

Vite proxya `/agents`, `/crews`, `/pool`, `/llm`, `/mcp`, `/connections` y
`/ws` hacia `127.0.0.1:8000`.

---

## App de escritorio (Windows)

```powershell
pip install -r requirements-desktop.txt
python desktop.py              # desarrollo: abre la ventana
python desktop.py --browser    # abre la UI en el navegador
python desktop.py --server-only --port 8765   # solo API (diagnóstico)
```

Compilar el ejecutable portable:

```powershell
.\build_desktop.bat
# equivale a: frontend + PyInstaller + conservar datos + ZIP limpio + SHA256
```

Resultado:

```text
dist/Harmonia/Harmonia.exe
dist/Harmonia-0.1.0-win64.zip
dist/Harmonia-0.1.0-win64.zip.sha256
```

SHA256 de la build validada:
`2e80993f0ce71418d18009db04ec8633cb8a97df8dec9ecf885dad709b13ab82`.

La carpeta portable contiene `_internal/` (runtime, UI y assets) y, al primer
arranque, crea junto al `.exe`:

```text
data/          SQLite, configuración de modelos, chat_memory.db (memoria por agente)
media/         imágenes y vídeos generados
logs/          logs y diagnóstico
outputs/       resultados de crews
agents_custom/ agentes .md editables
```

**No muevas solo el `.exe`:** distribuye la carpeta completa o el ZIP. Instálalo
en una ruta escribible (por ejemplo `%LOCALAPPDATA%\Programs\Harmonia`),
no en `Program Files`. Requiere **WebView2** (incluido con Edge/Windows 11).

Detalles, compilación manual y solución de problemas: [`docs/desktop.md`](docs/desktop.md).

---

## Seguridad

> [!WARNING]
> La app es **local-first y monousuario**. No tiene autenticación. Los agentes
> pueden ejecutar comandos/código con tus privilegios de Windows si les habilitas
> tools. No la expongas a Internet ni la uses con prompts/contenido no confiable.

- API en `127.0.0.1` por defecto; CORS limitado al dev server de Vite;
  WebSocket valida el `Origin`.
- Los errores 500 no devuelven detalle interno al cliente.
- Claves, tokens y configuración se guardan **en texto plano** en `data/` y
  `.env` (por diseño). No los subas al repositorio; el ZIP se genera sin datos.
- `run_command` usa allowlist + timeout + workdir limitado; `run_python` **no es
  un sandbox**. `http_get`/`http_post` pueden alcanzar URLs internas (riesgo
  SSRF). MCP stdio ejecuta el comando que configures.
- Riesgo principal: **prompt injection** sobre documentos/web/respuestas. Usa
  una VM o un usuario sin secretos para contenido no confiable.

Lee [`SECURITY.md`](SECURITY.md) y el informe de auditoría
[`docs/audit-2026-12-11.md`](docs/audit-2026-12-11.md).

---

## CLI, API y UI

### CLI principal

```powershell
python main.py run "Tema" --pipeline research_only
python main.py api --port 8000
python main.py health
python main.py agents list
python main.py tasks pipelines
python main.py mcp list
python main.py tools list
python main.py config show
python main.py db current
```

### Endpoints principales

| Endpoint | Descripción |
|---|---|
| `GET /health` | Estado de LLMs, MCP y base de datos |
| `GET /stats`, `GET /metrics` | Estadísticas y métricas Prometheus |
| `POST /crews/run`, `POST /crews/run/sync` | Ejecutar crew |
| `GET/POST /pool/submit`, `/pool/jobs` | Pool con prioridad |
| `GET/POST/DELETE /schedules` | Rutinas one-shot/intervalo/cron |
| `POST /agents/chat` | Chat de un asistente (con `mentions` y media) |
| `GET/POST/PUT/DELETE /agents/custom` | Agentes `.md` |
| `GET/PUT /llm/config`, `GET /llm/models` | Proveedores y catálogo |
| `GET/POST/PUT/DELETE /mcp/servers` | Servidores MCP |
| `POST /mcp/tools/call` | Llamar tool MCP |
| `GET/PUT /connections` | Drive/Figma/Canva/custom |
| `WS /ws/{client_id}` | Eventos en vivo |

Documentación completa: [`docs/api.md`](docs/api.md). Swagger: `/docs`.

### UI (12 secciones)

Chat · Dashboard · Crews · Pool · Rutinas · Agentes · Tareas · Métricas · MCP ·
Servicios · En vivo · Configuración.

---

## Integraciones y modelos

| Integración | Estado |
|---|---|
| Ollama local | ✅ Completo |
| OpenAI / Anthropic / NVIDIA NIM / OpenCode / custom OpenAI-compatible | ✅ Completo (API key) |
| MCP stdio / Streamable HTTP / SSE | ✅ Completo |
| Google Drive / Figma / Canva / REST custom | ✅ Lectura con token manual; ⏳ OAuth refresh pendiente |
| Imagen / vídeo OpenAI-compatible | ✅ Completo; ⏳ adaptadores propietarios pendientes |
| Media local (`media/`) | ✅ Completo |
| Agentes `.md` + perfil vivo | ✅ Completo |
| Menciones `@` + eventos | ✅ Completo |
| Pipeline multi-agente | ✅ Completo |
| Escritorio Windows | ✅ Portable; ⏳ instalador/firma/auto-update |

**Modelos multimodales:** el catálogo detecta chat, imagen, vídeo, audio y
embedding. Los modelos de imagen/vídeo aparecen cuando el proveedor tiene key y
endpoint configurados (`/images/generations` y `/videos` por defecto).
La media se guarda en `MEDIA_DIR` y se sirve en `/media/...`.

---

## Estructura del proyecto

```text
sistema_agentes/
├── main.py                 # CLI Typer (run, api, health, agents, tasks, mcp, tools, config, db)
├── desktop.py              # Launcher de escritorio (Uvicorn + pywebview/WebView2)
├── desktop.spec            # Receta PyInstaller (onedir)
├── desktop_version.txt     # Metadatos del .exe
├── build_desktop.ps1/.bat  # Build + ZIP + SHA256
├── requirements.txt        # Runtime backend
├── requirements-desktop.txt# pyinstaller + pywebview + pillow
├── src/
│   ├── agents/             # Factories, registry, agentes .md, agent_bus (@)
│   ├── api/                # FastAPI, rutas, WebSocket, UI estática
│   ├── config/             # Settings, LLM providers, service connections
│   ├── core/               # MessageBus, persistencia, pool, scheduler, métricas, logging
│   ├── crews/              # Flujos y CrewBuilder
│   ├── generation/         # Imagen/vídeo y media_store
│   ├── tasks/              # Contratos y factories de tareas/pipelines
│   └── tools/              # 17 tools locales + MCP + integraciones
├── frontend/               # React 19 + Vite + TypeScript
├── public/                 # Marca: icono.png y banner.png
├── assets/                 # iconos, banner y caché tiktoken offline
├── scripts/                # prepare_brand_assets.py (regenera marca)
├── agents_custom/          # Perfiles .md (revisar antes de publicar)
├── docs/                   # Arquitectura, API, UI, desktop, auditoría...
├── tests/                  # 249 tests (1 integración excluida)
├── deploy/observability/   # Prometheus + Grafana
├── migrations/             # Alembic
└── SECURITY.md             # Modelo de amenazas y checklist
```

---

## Testing y CI

```powershell
python -m pytest -q                 # 249 passing, 1 integración deseleccionada
python -m pytest -m integration     # requiere Ollama/red/MCP reales
cd frontend; npm run build          # tsc --noEmit + vite build
```

Cobertura funcional: agentes/tareas/factories, crews y pool, scheduler, bus,
persistencia, LLMs, proveedores, MCP, servicios, media, pipeline custom,
menciones, UI estática, launcher de escritorio y hardening de seguridad.

CI en GitHub Actions: [`.github/workflows/ci.yml`](.github/workflows/ci.yml)
instala dependencias, compila la UI y ejecuta los tests en cada push/PR.

Validación de escritorio realizada: `/health` en 3.5–5 s, UI/WebSocket 200,
`/media` sirviendo archivos, configuración en `data/` junto al `.exe`, cierre en
2.3–2.5 s, y ZIP extraído y probado en otra ruta.

---

## Limitaciones conocidas

- **Monousuario, sin autenticación/RBAC.** No apto para exponer a Internet.
- **Comunicación entre agentes explícita:** mención `@`, pipeline o crew; no hay
  un enjambre autónomo que se llame a sí mismo en bucle.
- **OAuth real pendiente** para Drive/Figma/Canva: hoy se pega un token de
  acceso; el refresh automático no está implementado.
- **Vídeo propietario**: solo adaptador OpenAI-compatible (`/videos`); APIs
  como Runway/Sora con contrato propio necesitan adaptador.
- **Mermaid** se muestra como bloque de código, no como diagrama renderizado.
- **Agent Builder visual** tiene formulario/editor `.md`; drag&drop canvas
  pendiente. **Task Designer** tiene visor; editor Monaco/variables pendiente.
- **Escritorio**: Windows x64, portable ZIP; sin instalador MSI/Inno, firma de
  código ni auto-update. `.exe` sin firmar puede activar SmartScreen.
- **Recursos**: sin quotas por crew (max_tokens/tiempo/RAM), sin OpenTelemetry
  distribuido ni memoria vectorial; son mejoras `COULD` del backlog.
- **Tools de código**: `run_python`/`run_command`/MCP no son un sandbox. No uses
  agentes con tools sobre contenido no confiable.

Roadmap y estado detallado: [`docs/todo.md`](docs/todo.md).

---

## Publicar en un repositorio

El proyecto está preparado para publicarse. Antes de subirlo:

```powershell
git init
git add .
git status --short
# Verifica que NO aparezcan: .env, data/, logs/, dist/, build/, outputs/, media/
git commit -m "feat: harmonia sistema agentes local-first con escritorio"
git remote add origin <URL>
git push -u origin main
```

Checklist rápido:

- [x] `.gitignore` excluye secretos, datos, logs y artefactos de build.
- [x] `.env.example`, `LICENSE`, `SECURITY.md`, `docs/desktop.md` y auditoría.
- [x] CI para tests + build de UI.
- [x] ZIP portable sin `data/` ni `.env`.
- [ ] Revisar `agents_custom/*.md`: pueden contener contexto personal.
- [ ] Confirmar que no hay claves reales en el commit (`oc_sk_`, `sk-`, `AIza`,
      `ghp_`, PEM, etc.).
- [ ] Publicar el ZIP/EXE como **Release**, no dentro del repositorio.
- [ ] Para distribución pública: firma de código, instalador y política de
      privacidad/seguridad.

---

## Documentación

- [`docs/desktop.md`](docs/desktop.md) — app de escritorio, build y datos.
- [`docs/teams.md`](docs/teams.md) — motor de equipos (modo proyecto): plan,
  requisitos, arquitectura, código, pruebas, revisión y documentación.
- [`docs/audit-2026-12-11.md`](docs/audit-2026-12-11.md) — auditoría de
  completitud, integración, seguridad y repo.
- [`SECURITY.md`](SECURITY.md) — modelo de amenazas y endurecimiento.
- [`docs/architecture.md`](docs/architecture.md) — arquitectura y C4.
- [`docs/api.md`](docs/api.md) — endpoints y WebSocket.
- [`docs/ui.md`](docs/ui.md) — UI React.
- [`docs/testing.md`](docs/testing.md) — estrategia y validaciones.
- [`docs/todo.md`](docs/todo.md) — backlog y estado.

---

## Licencia

MIT © 2026 Deiby. Ver [`LICENSE`](LICENSE).

> **Filosofía:** local-first por defecto, cloud opcional, datos y perfiles en
> archivos que puedes inspeccionar y mover. La privacidad depende de los
> proveedores que decidas conectar.
