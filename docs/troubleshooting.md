# Troubleshooting.md - Guía de Resolución de Problemas

> **Principio**: Diagnosticar → Aislar → Resolver → Documentar → Prevenir

---

## 🚨 Quick Diagnostic Commands

```bash
# Health check completo
python main.py health

# Verificar imports básicos
python -c "from src.config.llms import llm_fast; print('OK:', llm_fast.model)"

# Verificar BD
python -c "import asyncio; from src.core.persistence import persistence; asyncio.run(persistence.init_db()); print('DB OK')"

# Verificar Ollama
curl http://localhost:11434/api/tags

# Verificar imports críticos
python -c "from src.agents.fabrica_agentes import crear_investigador; a=crear_investigador(); print('Agent OK:', a.role)"
```

---

## 🔴 Errores Críticos (Bloqueantes)

### 1. `RuntimeError: no running event loop` ✅ RESUELTO
**Ubicación**: `src/crews/flujo_principal.py` → `_save_execution_sync()`
**Causa**: Llamada `asyncio.create_task()` desde código síncrono sin event loop.
**Fix Aplicado**: Wrapper síncrono con `asyncio.run()` + fallback a `create_task` si ya hay loop:
```python
def _save_execution_sync(data: Dict[str, Any]) -> str:
    try:
        return asyncio.run(save_execution(data))
    except RuntimeError:
        loop = asyncio.get_running_loop()
        loop.create_task(save_execution(data))
        return data.get("crew_id", "unknown")
```

### 2. `ModuleNotFoundError: No module named 'json_repair'`
**Causa**: Dependencia de CrewAI no instalada.
**Fix**:
```bash
pip install json-repair==0.64.10
```

### 3. `ImportError: cannot import name 'validate_core_schema' from 'pydantic_core'`
**Causa**: Versión incompatible de pydantic-core (2.50.5 vs 2.18.4 requerida por pydantic 2.7.4).
**Fix**:
```bash
pip install pydantic-core==2.18.4 pydantic==2.7.4 --force-reinstall
```

### 4. `FileNotFoundError: [WinError 2] El sistema no puede encontrar el archivo especificado` (MCP)
**Causa**: `npx` no encontrado (Node.js no instalado).
**Fix**:
```bash
# Instalar Node.js desde https://nodejs.org/
# Verificar:
npx --version
npm --version

# Luego reiniciar MCP servers
python main.py mcp start filesystem
```

### 5. `UnicodeEncodeError: 'charmap' codec can't encode character` (Windows)
**Causa**: Rich imprime emojis/braille no soportados en cp1252.
**Fix**:
```python
# En main.py, al crear Console:
console = Console(legacy_windows=False)  # O remover emojis de logs
```
O reemplazar emojis: `🚀` → `[*]`, `🟢` → `[OK]`, `🔴` → `[ERROR]`

---

## 🟠 Errores Altos (Funcionalidad Degradada)

### 5b. API deja de responder durante la ejecución de un crew ✅ RESUELTO
**Síntoma**: con un crew corriendo, `GET /`, `/health`, `/pool/jobs` hacen timeout; WebSocket se desconecta por "keepalive ping timeout".

**Diagnóstico** (clave):
```powershell
pip install py-spy
py-spy dump --pid <PID_del_python_api>
```
Si el **MainThread** está dentro de `litellm.completion` / `check_ollama_health` → bloqueo del event loop.

**Causas y fixes aplicados**:
1. `/health` (y `/health/ollama`) eran `async def` ejecutando funciones síncronas bloqueantes (LLM/subprocess) → ahora `await asyncio.to_thread(...)`; el health real usa `GET /api/tags` (instantáneo, sin generar tokens) + cache TTL.
2. `/crews/run` y `/crews/custom` esperaban al crew dentro del loop → ahora `asyncio.to_thread`.
3. `publish_sync` desde worker threads no despachaba handlers async → WS no recibía eventos. Fix: `message_bus.bind_loop(loop)` + `run_coroutine_threadsafe`.
4. Loguru con sink de consola a un pipe redirigido puede bloquear todos los threads (lock global) → sink a archivo rotativo siempre; consola solo en TTY.

**Regla de oro**: en FastAPI, **nunca** llamar código bloqueante (LLM, subprocess, HTTP síncrono, CrewAI) dentro de `async def` sin `asyncio.to_thread`.

### 6. Ollama Health Check: `'str' object has no attribute 'get'`
**Ubicación**: `src/config/llms.py:150` en `check_ollama_health()`
```python
resp = llm.call("OK")  # Retorna string, no dict
health[model_key] = {"status": "healthy", "response_preview": str(resp)[:50]}
# Pero código espera dict con .get()
```
**Fix**:
```python
# En check_ollama_health():
resp = llm.call("OK")
if isinstance(resp, str):
    health[model_key] = {"status": "healthy", "response_preview": resp[:50]}
else:
    health[model_key] = {"status": "healthy", "response_preview": str(resp)[:50]}
```

### 7. `sqlite3.IntegrityError: UNIQUE constraint failed: crewexecution.crew_id`
**Causa**: Tests reusan `crew_id` fijos (`"test_crew_123"`).
**Fix**: Usar UUID únicos en tests:
```python
import uuid
crew_id = f"test_{uuid.uuid4().hex[:8]}"
```

### 8. `MCPConnectionError: Error iniciando servidor filesystem: [WinError 2]`
**Causa**: `subprocess.Popen(["npx", ...])` falla porque `npx` no en PATH.
**Verificación**:
```bash
where npx
# Si no encontrado → Instalar Node.js
```
**Workaround**: Deshabilitar MCP en `.env`:
```bash
MCP_FILESYSTEM_ENABLED=false
MCP_GIT_ENABLED=false
MCP_SQLITE_ENABLED=false
MCP_HTTP_ENABLED=false
```

### 9. `TypeError: Secondary flag is not valid for non-boolean flag` (Typer) ✅ RESUELTO
**Causa**: `typer==0.12.3` es incompatible con `click>=8.5.x` (que instala crewai/litellm). Los flags `--flag/--no-flag` y booleanos en general crashean.
**Síntomas secundarios**: `--help` exit code 1, booleanos devuelven `None`.
**Fix Aplicado** (en `pyproject.toml` / `requirements.txt`):
```bash
pip install "typer>=0.16" "rich>=13.8"
```
```toml
"typer>=0.16.0",
"rich>=13.8.0",
```
Con Typer moderno los flags funcionan nativamente:
```python
use_mcp: bool = typer.Option(False, "--mcp/--no-mcp", help="...")
verbose: bool = typer.Option(True, "--verbose/--quiet", help="...")
```
**NO usar** el workaround de `str` con "auto/true/false" (era para Typer viejo + typer mal configurado).

---

## 🟡 Errores Medios (Warnings / UX)

### 10. `Tool no encontrada: filesystem` (Warning repetido)
**Causa**: `get_available_tools(["filesystem"])` busca nombre exacto en `TOOL_REGISTRY`.
**Causa Real**: Las tools `@tool` se registran con nombre de función (`read_file`), no categoría.
**Fix**: Usar nombres de función correctos:
```python
# En agent factory defaults:
"investigador": ["read_file", "list_files", "http_get", "sqlite_query"],
# NO: ["filesystem", "http", "git"]
```

### 11. `PydanticDeprecatedSince20: @validator` warnings
**Causa**: CrewAI usa Pydantic v1 style validators.
**Acción**: Ignorar (upstream), o pin CrewAI version compatible.

### 12. `DeprecationWarning: datetime.datetime.utcnow()`
**Fix**: Reemplazar en código propio:
```python
# Antes:
datetime.utcnow()
# Después:
datetime.now(timezone.utc)
# O para compatibilidad:
from datetime import datetime, timezone
datetime.now(timezone.utc).replace(tzinfo=None)
```

### 13. Crear agente tarda mucho o usa plantilla
**Síntoma**: el botón "Crear agente" queda en "Diseñando agente…" o el `.md` tiene texto genérico.
**Causa**: la generación con IA llama al LLM local (CPU). Con `fast` tarda ≈30–60s; si Ollama no responde o el modelo devuelve un formato inválido, se usa la plantilla determinista.
**Acciones**:
- Verificar `python main.py health` (Ollama `[OK]`).
- Usar modelo `fast` y un contexto conciso (3–8 líneas).
- El `.md` siempre queda válido y editable en **Agentes** → seleccionar agente.

### 14. El chat no muestra historial o responde 502
**Causa**: `data/chats/<agent_id>.json` corrupto, agente inexistente o LLM caído.
**Acciones**:
- `GET /agents/chat/<agent_id>` para ver el JSON persistido.
- `DELETE /agents/chat/<agent_id>` para limpiar la conversación.
- Revisar `logs/sistema_agentes_*.log`; si el LLM no responde, el mensaje del usuario queda guardado y se puede reintentar.

### 15. Un agente `.md` no aparece en la lista
**Causa**: frontmatter inválido o archivo fuera de `agents_custom/`.
**Acciones**:
- Validar que empiece con `---`, tenga `name`, `role` y cierre con `---`.
- Revisar el warning `Agente .md inválido <archivo>` en los logs.
- Guardarlo desde la UI (Agentes → Ver `.md` → Guardar) para normalizarlo.

### 16. Proveedor cloud: `No se pudo conectar` / 401 / 429
**Causa**: API key inválida/expirada, modelo incorrecto, base URL mal escrita o límite de rate.
**Acciones**:
- En **Configuración → Conexiones de proveedores** guarda la key una vez; luego en el slot pulsa **Probar conexión**.
- Verificar que la Base URL sea la del proveedor (OpenAI: `https://api.openai.com/v1`; NVIDIA NIM: `https://integrate.api.nvidia.com/v1`; OpenCode Go: `https://opencode.ai/inference/go/openai/v1`).
- Si la key está guardada, dejar el campo vacío al guardar la conserva; marcar “Borrar key guardada” para eliminarla.
- 429: esperar o bajar `max_tokens`/concurrencia (`CREW_POOL_MAX_CONCURRENCY=1`).

### 21. “El modelo no respondió: … respuesta vacía”
**Causa**: modelos razonadores (p. ej. `deepseek-v4.1-flash`) consumen todo `max_tokens` en `reasoning_content` y dejan `content` vacío con `finish_reason=length`.
**Solución implementada**:
- El backend usa **streaming** y reintenta automáticamente escalando tokens: p. ej. 2500 → 5000 → **8192** (tope configurable con `HARMONIA_CHAT_MAX_TOKENS`). En los reintentos envía `reasoning_effort: low` si el proveedor lo soporta (`HARMONIA_REASONING_EFFORT`).
- El chat usa **2500** por defecto; para documentos largos selecciona **Muy detallada (8192)** en el compositor (o `max_tokens=8192` en la API).
- Si aun así queda vacío, el error indica el `finish_reason`; cambia a un modelo no razonador (p. ej. `glm-5.3-flash`, `qwen3.8-flash`) o a otro proveedor.
- **Progreso y watchdog**: mientras el modelo trabaja, la UI consulta `GET /agents/chat/progress/{agent_id}` cada 2 s (sin gastar tokens) y muestra si está razonando, escribiendo, reintentando, cuántos caracteres lleva y cuánto tiempo lleva sin actividad. Si el stream deja de emitir actividad más de `HARMONIA_STALL_SECONDS` (60 s por defecto), la llamada se cancela para no seguir consumiendo tokens y se informa del estancamiento.
- En el **motor de equipos**, cada llamada LLM emite eventos `agent.heartbeat` (cada `TEAMS_HEARTBEAT_SECONDS`, 15 s por defecto) para distinguir un agente que sigue trabajando de uno colgado.

### 17. “Consolidar” no añade conocimiento
**Causas**: la bitácora está vacía, el LLM consideró que no había aprendizajes nuevos (`SIN_APRENDIZAJES`) o `auto_learn: false`.
**Acciones**:
- Conversar al menos una vez con el agente (cada respuesta escribe en `# Bitácora`).
- Editar el `.md` y poner `auto_learn: true` si está desactivado.
- Revisar el log: si el LLM falla, el endpoint devuelve 502 con el detalle.
- La bitácora se limita a 12 entradas y el conocimiento a 30 viñetas para no inflar el system prompt.

### 18. El `.md` no muestra la última interacción
**Causa**: la conversación falló (no hubo respuesta) o se está usando un agente built-in (los templates de sistema no tienen `.md` propio).
**Acciones**:
- Solo se registra actividad tras una respuesta exitosa del chat o al terminar/fallar una tarea de crew.
- Los agentes personalizados (`custom:<slug>`) actualizan su archivo; los built-in no.
- Verificar permisos de escritura en `agents_custom/`.

### 19. `400 El pipeline 'custom_agent' requiere config.custom_agent_id`
**Causa**: se encoló una tarea de agente sin indicar el `.md`, o el agente fue eliminado.
**Fix**:
```json
{"tema": "...", "pipeline": "custom_agent",
 "config": {"custom_agent_id": "custom:mi-agente", "custom_model": "fast", "custom_tools": []}}
```
- Comprobar `GET /agents/custom` que el `agent_id` exista.
- `custom_tools` ausente usa las tools del `.md`; `[]` desactiva tools (recomendado con 3B).

### 20. La interfaz se ve con otro tema
**Causa**: el sistema ahora usa únicamente el tema oscuro de `referencias/2.png`; no hay selector de tema.
**Acciones**:
- Recarga con `Ctrl+F5` para descartar CSS antiguo en caché.
- Verifica que `theme.ts` fuerza `data-theme="dark"` y que `styles.css` termina con el bloque `REFERENCE THEME`.
- No uses `?theme=light`; ya no cambia la apariencia.

### 22. MCP: `Node.js/npx no disponible` o el servidor no arranca
**Causa**: Node no instalado, `npx` no está en PATH, comando/argumentos incorrectos o servidor remoto con transporte equivocado.
**Acciones**:
- `node --version` y `where npx` deben responder; reinicia la API después de instalar Node.
- En **MCP → Nuevo servidor**, para `stdio` usa comando `npx` y argumentos como `-y @modelcontextprotocol/server-filesystem C:\ruta`.
- Para servidores remotos usa **Streamable HTTP** (`https://.../mcp`) o **SSE** (`https://.../sse`), no stdio.
- Revisa `last_error` en la tarjeta y los logs (`MCP[...] stderr`); el servidor debe hablar JSON-RPC por stdio.
- Los servidores quedan en `data/mcp_servers.json`; bórralo solo si quieres resetear todos.

### 24. La mención `@` no llama al asistente
**Causas**: el nombre no coincide, el agente fue eliminado, se mencionó al mismo agente actual o el historial del destino está lleno de llamadas fallidas.
**Acciones**:
- Escribe `@` y selecciona el asistente del desplegable; eso envía el ID exacto.
- Si lo escribes a mano, usa el nombre visible completo (`@Redactor de Actas`) o un slug único (`@redactor-de-actas`).
- No se puede llamar al agente que tiene abierto el chat; el selector lo excluye.
- Revisa `GET /agents/chat/<agent_id>` para ver la llamada persistida y el mensaje de error.
- Si el modelo destino tarda o falla, la respuesta de error aparece como burbuja del agente mencionado; revisa los logs `agent.call.failed`.

### 25. Llamada directa `@`: `litellm.Timeout ... Timeout passed=300.0`
**Síntoma**: la burbuja del agente mencionado muestra `Read timed out` después de ~5 minutos (302 s).

**Causa verificada** (2026-12-12): el agente destino usaba Ollama local en CPU. En el log de Ollama se veía:
```text
slot print_timing: ... | n_gen = 445 | tg = 2.36 t/s
[GIN] ... 11:51:05 | 500 | 5m0s | POST "/api/generate"
```
El prompt tenía 1586 tokens (procesarlos tardó ~106 s) y la generación iba a **2,3–2,4 tokens/s**. El código cortaba a los 300 s fijos; el modelo aún estaba generando y Ollama canceló la tarea. No era un cuelgue ni un contexto inválido: era lentitud real del modelo local.

**Diagnóstico**:
```powershell
ollama ps
Get-Content "$env:LOCALAPPDATA\Ollama\server.log" -Tail 60
Get-Content "logs\sistema_agentes_$(Get-Date -Format yyyyMMdd).log" -Tail 40
```
- `ollama ps` debe mostrar el modelo; `PROCESSOR 100% CPU` confirma que no hay GPU.
- En `server.log`, `tg = X t/s` es la velocidad de generación real.

**Acciones**:
- Para llamadas largas, configura el slot `reasoning` con un modelo cloud (en esta instalación: `opencode/deepseek-v4.1-flash`). La misma carga de ~6000 caracteres pasó de timeout a **7,2 s**.
- Si debes usar Ollama local, no pidas respuestas de 2500 tokens: el backend ahora limita el local a **900 tokens** y **900 s**, y las llamadas directas muestran una pista cuando hay timeout.
- Para habilitar la iGPU Vega 8 (opcional): define `OLLAMA_IGPU_ENABLE=1`, reinicia Ollama y compara `tg` en `server.log`. En este equipo Ollama la descartaba (`dropping integrated GPU`).
- No uses `max_tokens` altos con modelos de 3B en CPU; 900 tokens ya pueden tardar ~6–7 minutos.

### 26. El agente destino dice “no tengo canal para llamar a @X” aunque la llamada sí ocurrió
**Síntoma**: al pedir “habla con @Cheiviz y @Arquitecto…”, los agentes responden que no pueden enviar mensajes, pero en el historial aparecen las respuestas y los `call_id`.

**Causa**: la llamada directa sí se ejecutó (la app enruta las menciones fuera del modelo), pero el prompt del destino incluía el mensaje meta del usuario (“habla con @Cheiviz…”) y los errores de intentos anteriores. El modelo interpretaba que **él** debía hacer las llamadas y se negaba a simularlas.

**Solución implementada**:
- El contexto del origen ya **no incluye** el mensaje actual: se envía aparte como “Pedido del usuario para ti”.
- El prompt del destino aclara: “La aplicación ya procesó las menciones @… no necesitas ni puedes llamar a otros agentes… responde con tu aporte concreto”.
- Se filtran los mensajes de error de llamadas anteriores y se marca el texto recortado.
- Los siguientes destinos sí reciben los aportes exitosos de los anteriores.
- Regla global: los agentes no pueden iniciar llamadas; solo la aplicación las ejecuta cuando el usuario usa `@`.

**Mientras no se recompile el `.exe`**, para evitar la confusión pide la tarea directamente al destino:
`@Cheiviz y @Arquitecto de Documentación Técnica, con este contexto, planteen las bases del sistema.`

### 23. Servicio externo: 401/403/404 al probar Drive, Figma o Canva
**Causa**: token caducado, scopes insuficientes, servicio deshabilitado o `test_path` incorrecto.
**Acciones**:
- Guarda el token y deja **Habilitada** marcado; sin token la API rechaza habilitar.
- Drive: token OAuth2 con `drive.readonly` o `drive.file`; prueba `/about`.
- Figma: Personal Access Token; se envía en `X-Figma-Token`; prueba `/me`.
- Canva: token OAuth2 de Connect API; prueba `/users/me` y ajusta **Ruta de prueba** si tu app usa otra.
- Un token OAuth caduca: genera uno nuevo y vuelve a guardarlo. El refresh automático aún no está implementado.
- Si la tool devuelve `ok: false`, el mensaje incluye el HTTP status y un preview de la respuesta.

---

## 🔍 Debugging Techniques

### Logs Estructurados (JSON)
```bash
# En .env:
LOG_LEVEL=DEBUG
LOG_FORMAT=json

# Output ejemplo:
{"level":"DEBUG","time":"2026-12-10T10:00:00","module":"src.core.message_bus","message":"Published crew.started","event_id":"evt_001"}
```

### Message Bus History
```python
# Ver eventos recientes
python -c "
from src.core.message_bus import message_bus
for e in message_bus.get_history(limit=20):
    print(f'{e.timestamp} | {e.topic} | {e.payload}')
"
```

### Persistence Inspection
```bash
# Ver ejecuciones
sqlite3 data/sistema_agentes.db "SELECT crew_id, tema, status, duration_seconds FROM crew_execution ORDER BY started_at DESC LIMIT 10;"

# Ver agentes de una ejecución
sqlite3 data/sistema_agentes.db "SELECT agent_name, status, duration_seconds FROM agent_execution WHERE crew_execution_id='<id>';"
```

### Ollama Debug
```bash
# Ver modelos cargados
curl http://localhost:11434/api/ps

# Test directo (Windows PowerShell)
Invoke-RestMethod -Method Post -Uri http://localhost:11434/api/generate `
  -Body '{"model":"llama3.2:3b","prompt":"Di Hola","stream":false}' `
  -ContentType 'application/json'

# Ver logs Ollama
# Windows: %USERPROFILE%\.ollama\logs
```

**¿Está generando o colgado?** En Windows, el runner del modelo es un proceso aparte:
```powershell
Get-Process | Sort-Object CPU -Descending | Select-Object -First 5 Name, CPU, WorkingSet64
# Si ves 'llama-server' con CPU subiendo y ~2-3GB RAM -> está generando (normal en CPU)
# Si llama-server no existe y /api/generate timeout -> reiniciar:
Stop-Process -Name "ollama app","ollama","llama-server" -Force -ErrorAction SilentlyContinue
Start-Process "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" -ArgumentList "serve" -WindowStyle Hidden
```

⚠️ **No matar clientes Python durante una generación**: pueden dejar requests huérfanas que bloquean la cola de Ollama (procesa 1 request a la vez por modelo). Si pasa, reinicia Ollama como arriba.

### MCP Debug
```bash
# Ver servers registrados
python -c "
from src.tools.mcp_client import mcp_client
for s in mcp_client.list_servers():
    print(f'{s.name}: enabled={s.enabled}, connected={mcp_client.is_connected(s.name)}')
"

# Test tool directa
python -c "
from src.tools.mcp_client import mcp_client
result = mcp_client.call_tool('filesystem', 'read_file', {'path': 'README.md'})
print(result[:200])
"
```

---

## 🛠️ Fixes Comunes por Componente

### Config / Settings
| Problema | Solución |
|----------|----------|
| `.env` no carga | Verificar `python-dotenv` instalado, archivo en root |
| Validación falla | Revisar `field_validator` en `settings.py` |
| Paths Windows | Usar `Path()` y `/` operator, no `os.path.join` |

### Agents / Tasks
| Problema | Solución |
|----------|----------|
| Agent no usa tools | Verificar `agent.tools` list, `allow_delegation=False` |
| Task no recibe context | Verificar `context=[prev_task]` en factory |
| Pipeline no ejecuta orden | Revisar `context_tasks` en TaskSpec, Kahn's algorithm |

### LLM / tiktoken / agentes
| Problema | Solución |
|----------|----------|
| `Unknown encoding cl100k_base. Plugins found: []` | PyInstaller no incluyó el namespace package `tiktoken_ext`. El `desktop.spec` ahora copia el directorio real y añade `collect_submodules("tiktoken_ext")`; recompila con `build_desktop.bat`. El launcher también siembra `assets/tiktoken` en `data/tiktoken` para evitar descarga en el primer uso. |
| Una llamada `@` tarda mucho | Los modelos locales de razonamiento pueden tardar minutos. El sidebar muestra `escribiendo…`/`esperando respuesta…` y el tiempo transcurrido. Espera a que termine; el backend bloquea una segunda llamada simultánea al mismo agente. |

### API / WebSocket
| Problema | Solución |
|----------|----------|
| CORS error | Solo se permiten los orígenes dev de Vite (`5173`/`4173`). La UI de producción es same-origin; no uses el frontend en otro puerto sin añadirlo a `dev_origins`. |
| WS disconnect | Heartbeat ping cada 30s, reconexión automática |
| Reload no funciona | `uvicorn main:create_app --reload --factory` |

---

## 📋 Checklist de Recuperación

### Sistema no inicia
- [ ] `python -c "import src"` → Sin errores import
- [ ] `python main.py health` → Ollama + DB OK
- [ ] `ollama serve` corriendo en puerto 11434
- [ ] `.env` existe y válido

### Crews fallan
- [ ] `python main.py run "Test" --pipeline research_only --no-mcp` → Completa
- [ ] Verificar `outputs/*.md` generados
- [ ] Logs: `crew.started` → `crew.completed` en MessageBus
- [ ] `python main.py db stats` → `failed_crews` sin incrementar

### Errores de tools en agentes
- [ ] `python main.py tools list` → verificar nombres exactos (`read_file`, no `filesystem`)
- [ ] `python main.py agents list` → verificar Default Model
- [ ] Log DEBUG: `Created agent: X (model=Y, tools=N)` — N debe ser > 0

### Performance
- [ ] RAM < 14GB (dejar 2GB SO)
- [ ] `CREW_MAX_RPM=10` respeta límite
- [ ] Un crew a la vez (`Process.sequential`)

---

## 📞 Escalation Path

1. **Auto-fix**: Revisar esta guía → Aplicar fix conocido
2. **Debug**: Ejecutar comandos diagnóstico → Aislar componente
3. **Logs**: `LOG_LEVEL=DEBUG LOG_FORMAT=json` → Analizar traza
4. **Minimal Repro**: Test unitario aislado → Confirmar bug
4. **Issue**: Documentar en `docs/memory.md` → Fix + Test + PR

---

## 📚 Referencias Rápidas

| Comando | Descripción |
|---------|-------------|
| `python main.py health` | Health check completo |
| `python main.py config show` | Ver config actual |
| `python main.py agents list` | Listar agentes |
| `python main.py tasks pipelines` | Listar pipelines |
| `python main.py mcp list` | Listar MCP servers |
| `pytest tests/ -v -m "not integration"` | Tests unitarios |
| `ruff check src/` | Linting |
| `mypy src/` | Type checking |

---

> **Nota**: Mantener este archivo actualizado. Cada fix nuevo → añadir entrada aquí con fecha y versión.