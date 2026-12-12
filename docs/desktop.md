# App de escritorio · Harmonia (Windows)

**Harmonia · Sistema Agentes** se empaqueta con **PyInstaller + pywebview** y se
ejecuta en una ventana nativa sobre **WebView2** (el motor de Microsoft Edge).
No requiere Python ni Node instalados en el equipo de destino.

![Vista de la app empaquetada](desktop-preview.png)

## Estado de validación

Probado en Windows 11 con WebView2 158: arranque limpio en 3.5–6 s, UI y
WebSocket conectados, `/media` sirviendo archivos, configuración escrita en
`data/` junto al `.exe` y cierre limpio en 2.3–2.5 s. También se validó
extrayendo el ZIP en otra carpeta (sin rutas absolutas).

## Contenido del paquete

```
Harmonia/
  Harmonia.exe           ← doble clic para abrir
  _internal/             ← runtime, UI compilada, icono y banner
  data/                  ← se crea al primer arranque
  media/                 ← imágenes y vídeos generados
  logs/                  ← logs de la API y del launcher
  outputs/               ← resultados de crews
  agents_custom/         ← agentes .md editables
  .env.example           ← variables opcionales
  LEEME.txt              ← guía rápida
  LICENSE                ← MIT
  SECURITY.md            ← modelo de amenazas y alcance local
```

El ejecutable hace `chdir` a su propia carpeta, así que **todos los datos viven
junto al programa**. Copia la carpeta completa (no solo el `.exe`).

## Ejecutar

- **Normal:** doble clic en `Harmonia.exe`. Muestra un splash con la marca
  mientras arranca la API en un puerto libre (`127.0.0.1`), ajusta la ventana al
  tamaño de pantalla y abre la UI.
- **Puerto fijo:** `Harmonia.exe --port 8765`
- **Solo API (diagnóstico):** `Harmonia.exe --server-only --port 8765`
  La salida se escribe en `logs/desktop.log`.
- **Navegador:** `Harmonia.exe --browser`
- **DevTools de WebView2:** `Harmonia.exe --debug`

Al cerrar la ventana se apaga Uvicorn y el proceso termina.

## Rutas de datos

| Dato | Ruta |
|------|------|
| Base de datos SQLite | `data/sistema_agentes.db` (nombre interno conservado) |
| Configuración de modelos | `data/llm_config.json` |
| Conexiones de proveedores | `data/llm_connections.json` |
| Servicios externos (Drive/Figma/Canva) | `data/service_connections.json` |
| Servidores MCP | `data/mcp_servers.json` |
| Conversaciones por agente | `data/chat_memory.db` (SQLite) |
| JSON antiguos de chats | `data/chats/` (se migran automáticamente) |
| Perfil de WebView2 (localStorage) | `data/webview/` |
| Caché de vocabularios tiktoken | `data/tiktoken/` |
| Imágenes y vídeos | `media/AAAAMM/` |
| Logs | `logs/` |
| Resultados de crews | `outputs/` |

Las rutas se pueden sobreescribir con `AGENTS_CUSTOM_DIR`, `CHATS_DIR`,
`CHAT_DB_PATH`, `MEDIA_DIR`, `LLM_CONFIG_PATH`, `LLM_CONNECTIONS_PATH`,
`DATABASE_URL`, `MCP_SERVERS_PATH` y `SERVICE_CONNECTIONS_PATH`.

## Configurar modelos

1. Abre **Configuración → Conexiones de proveedores**.
2. Pega la API key y el endpoint del proveedor (OpenAI, Anthropic, OpenCode,
   NVIDIA u otro compatible con OpenAI).
3. En **Modelos** asigna el proveedor/modelo a `fast`, `reasoning`, `code` y,
   si aplica, `embedding`.
4. Para Ollama no hace falta key: por defecto usa `http://localhost:11434` y
   el catálogo detecta los modelos instalados.

Los modelos de imagen/vídeo aparecen cuando el proveedor tiene key y endpoint
configurados (`/images/generations` y `/videos` por defecto). La media se
guarda en `media/` y se sirve en `/media/...`.

> Las claves se guardan **en claro** en `data/llm_config.json` y
> `data/llm_connections.json`, junto al ejecutable. No compartas esa carpeta.
> El ZIP se genera sin `data/` ni `.env` para no filtrar claves.

### Migrar tu configuración actual

Para reutilizar la configuración del proyecto, copia a la carpeta del
ejecutable (después del primer arranque o antes, creando `data/`):

- `data/llm_config.json` (modelos y claves)
- `data/llm_connections.json`
- `data/service_connections.json`
- `data/mcp_servers.json`
- `data/chat_memory.db` (memoria por agente; recomendado)
- `data/chats/` (solo si vienes de una versión anterior; se migra)
- `agents_custom/*.md` (si no quieres la semilla de ejemplo)

No copies el `.env` del proyecto si vas a compartir la carpeta: contiene las
claves en texto plano. En su lugar, configura los proveedores desde la UI.

## Marca e iconos

- Icono fuente: `public/icono.png` → `assets/app.ico` (`.exe`/ventana) y
  `frontend/src/assets/harmonia-icon.png` (sidebar/favicon).
- Banner fuente: `public/banner.png` → `frontend/src/assets/harmonia-banner.png`
  (pantalla de bienvenida) y cabecera del README.
- El splash y los metadatos del `.exe` usan la marca Harmonia.

## Compilar

Requisitos de build: Python 3.12, Node 18+ y las dependencias de
`requirements.txt`, más las del launcher:

```powershell
python -m pip install -r requirements-desktop.txt
```

Compilación completa:

```powershell
.\build_desktop.ps1
# Si ExecutionPolicy bloquea el script:
.\build_desktop.bat
```

El script:

1. Regenera el icono/favicon desde `public/icono.png` (`scripts/prepare_brand_assets.py`)
   y compila el frontend (`frontend/dist`).
2. Ejecuta `python -m PyInstaller desktop.spec --noconfirm --clean`.
3. Conserva `data/`, `media/`, `logs/`, `outputs/` y `agents_custom/` de la
   instalación existente, y copia `.env.example`, `LEEME.txt`, `LICENSE` y
   `SECURITY.md`.
4. Genera un ZIP limpio (sin datos) y su `.sha256`.

Pasos manuales equivalentes:

```powershell
cd frontend
cmd /c "npm install"   # solo la primera vez
cmd /c "npm run build"
cd ..
python -m PyInstaller desktop.spec --noconfirm --clean
```

## Notas y limitaciones

- **Windows 10/11 x64**. WebView2 suele venir con Edge; si falta, instala el
  [WebView2 Evergreen Runtime](https://developer.microsoft.com/microsoft-edge/webview2/).
- El `.exe` no está firmado: Windows SmartScreen puede pedir confirmación la
  primera vez. Firma el binario con un certificado de código si lo distribuyes.
- Para el ZIP portable, instala en una carpeta escribible (por ejemplo
  `%LOCALAPPDATA%\Programs\Harmonia`), **no** en `Program Files`, porque la app
  escribe datos junto al ejecutable.
- Tauri se descartó para esta entrega porque el equipo no tiene Rust instalado;
  pywebview reutiliza el mismo backend web y evita esa dependencia.
- Si el arranque falla, revisa `logs/desktop.log` y `logs/desktop-crash.log`.
  La UI no muestra errores de arranque porque la ventana aún no existe.
