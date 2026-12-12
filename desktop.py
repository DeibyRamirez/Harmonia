"""Launcher de escritorio de Harmonia · Sistema Agentes.

Arranca FastAPI local y abre la UI en una ventana nativa con pywebview
(WebView2 en Windows). También puede ejecutarse solo como servidor para
diagnóstico:

    python desktop.py --server-only
"""
from __future__ import annotations

import argparse
import base64
import os
import shutil
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "Harmonia"
APP_TAGLINE = "Sistema Agentes"
DEFAULT_WIDTH = 1440
DEFAULT_HEIGHT = 940

SPLASH_HTML = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; }
  body {
    display: grid; place-items: center; overflow: hidden;
    background: radial-gradient(circle at 50% 38%, #10141d 0%, #08090c 62%);
    color: #e8eaf0; font-family: "Segoe UI", system-ui, sans-serif;
  }
  .wrap { text-align: center; transform: translateY(-3vh); }
  .logo-img {
    display: block; width: 96px; height: 96px; margin: 0 auto 20px;
    border-radius: 22px; box-shadow: 0 0 0 1px #232a34, 0 18px 50px rgba(0, 0, 0, .55);
  }
  .logo-fallback {
    display: grid; place-items: center; width: 96px; height: 96px;
    margin: 0 auto 20px; border-radius: 22px; background: #121722;
    color: #f2c230; font-size: 44px; font-weight: 700;
  }
  h1 { font-size: 21px; letter-spacing: .22em; text-transform: uppercase;
    margin: 0 0 4px; font-weight: 700; }
  .tagline { color: #f2c230; font-size: 9px; letter-spacing: .26em;
    text-transform: uppercase; margin-bottom: 10px; }
  p { margin: 0; color: #8b93a7; font-size: 13px; }
  .bar { width: 168px; height: 3px; margin: 26px auto 0; background: #1a2030;
    border-radius: 99px; overflow: hidden; }
  .bar span { display: block; width: 42%; height: 100%; border-radius: 99px;
    background: linear-gradient(90deg, #f2c230, #22c7b8);
    animation: slide 1.15s ease-in-out infinite; }
  @keyframes slide {
    0% { transform: translateX(-110%); }
    100% { transform: translateX(360%); }
  }
</style>
</head>
<body>
  <div class="wrap">
    __BRAND_ICON__
    <h1>Harmonia</h1>
    <div class="tagline">Sistema Agentes</div>
    <p>Iniciando servicios locales\u2026</p>
    <div class="bar"><span></span></div>
  </div>
</body>
</html>"""

ERROR_HTML = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; }
  body {
    display: grid; place-items: center; overflow: hidden;
    background: #08090c; color: #e8eaf0;
    font-family: "Segoe UI", system-ui, sans-serif;
  }
  .wrap { max-width: 520px; padding: 32px; text-align: center; }
  .logo-img {
    display: block; width: 64px; height: 64px; margin: 0 auto 20px;
    border-radius: 16px; box-shadow: 0 0 0 1px #232a34;
  }
  .logo-fallback {
    display: grid; place-items: center; width: 64px; height: 64px;
    margin: 0 auto 20px; border-radius: 16px; background: #121722;
    color: #f2c230; font-size: 30px; font-weight: 700;
  }
  h1 { font-size: 19px; margin: 0 0 10px; }
  p { color: #9aa2b5; font-size: 13.5px; line-height: 1.6; margin: 0 0 8px; }
  code { background: #121722; border: 1px solid #222a3a; border-radius: 6px;
    padding: 2px 6px; font-family: "Cascadia Mono", Consolas, monospace;
    font-size: 12px; color: #c9d4ea; }
</style>
</head>
<body>
  <div class="wrap">
    __BRAND_ICON__
    <h1>Harmonia no pudo iniciar</h1>
    <p>La API local no respondi\u00f3 en el puerto <code>__PORT__</code>.</p>
    <p>Revisa <code>logs\\desktop.log</code> y <code>logs\\desktop-crash.log</code>,
       cierra esta ventana y vuelve a abrir el programa.</p>
  </div>
</body>
</html>"""


def brand_icon_html() -> str:
    """Devuelve el icono embebido para el splash (sin depender de rutas web)."""
    for name in ("icono-tight.png", "icono.png"):
        try:
            path = bundle_directory() / "assets" / name
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            return f'<img class="logo-img" src="data:image/png;base64,{data}" alt="Harmonia">'
        except OSError:
            continue
    return '<div class="logo-fallback">H</div>'


def splash_html() -> str:
    return SPLASH_HTML.replace("__BRAND_ICON__", brand_icon_html())


def window_size() -> tuple[int, int]:
    """Ajusta la ventana inicial al tama\u00f1o de pantalla disponible."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        screen_w = int(user32.GetSystemMetrics(0))
        screen_h = int(user32.GetSystemMetrics(1))
        width = min(DEFAULT_WIDTH, max(1000, int(screen_w * 0.92)))
        height = min(DEFAULT_HEIGHT, max(640, int(screen_h * 0.88)))
        return width, height
    except Exception:
        return DEFAULT_WIDTH, DEFAULT_HEIGHT


def app_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def bundle_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", app_directory()))
    return app_directory()


def ensure_standard_streams() -> None:
    """En modo ventana (PyInstaller --noconsole), stdout/stderr son None.

    Redirigirlos a `logs/desktop.log` evita fallos de librerías que escriben
    en consola y deja un rastro legible si el arranque falla.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        logs_dir = app_directory() / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        stream = open(logs_dir / "desktop.log", "a", encoding="utf-8", buffering=1)
    except Exception:
        return
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def prepare_environment(app_dir: Path) -> None:
    os.chdir(app_dir)
    for folder in ("data", "data/chats", "media", "logs", "outputs", "agents_custom"):
        (app_dir / folder).mkdir(parents=True, exist_ok=True)

    # Semilla de agentes de ejemplo incluida en el paquete. Solo se copia si
    # el usuario aún no tiene ningún .md propio.
    agents_dir = app_dir / "agents_custom"
    seed_dir = bundle_directory() / "agents_custom_seed"
    if seed_dir.is_dir() and not any(agents_dir.glob("*.md")):
        for source in seed_dir.glob("*.md"):
            shutil.copy2(source, agents_dir / source.name)

    # tiktoken descarga sus vocabularios a una caché. Incluimos cl100k_base
    # para que LiteLLM funcione sin red y usamos una caché escribible local.
    tiktoken_dir = app_dir / "data" / "tiktoken"
    tiktoken_dir.mkdir(parents=True, exist_ok=True)
    tiktoken_seed = bundle_directory() / "assets" / "tiktoken"
    if tiktoken_seed.is_dir():
        for source in tiktoken_seed.iterdir():
            if source.is_file():
                target = tiktoken_dir / source.name
                if not target.exists():
                    shutil.copy2(source, target)
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(tiktoken_dir))

    os.environ.setdefault("AGENTS_CUSTOM_DIR", str(agents_dir))
    os.environ.setdefault("CHATS_DIR", str(app_dir / "data" / "chats"))
    os.environ.setdefault("CHAT_DB_PATH", str(app_dir / "data" / "chat_memory.db"))
    os.environ.setdefault("MEDIA_DIR", str(app_dir / "media"))
    os.environ.setdefault(
        "DATABASE_URL", "sqlite+aiosqlite:///./data/sistema_agentes.db"
    )
    os.environ.setdefault(
        "LLM_CONFIG_PATH", str(app_dir / "data" / "llm_config.json")
    )
    os.environ.setdefault(
        "LLM_CONNECTIONS_PATH", str(app_dir / "data" / "llm_connections.json")
    )
    os.environ.setdefault(
        "MCP_SERVERS_PATH", str(app_dir / "data" / "mcp_servers.json")
    )
    os.environ.setdefault(
        "SERVICE_CONNECTIONS_PATH",
        str(app_dir / "data" / "service_connections.json"),
    )


def free_port(preferred: int = 0) -> int:
    if preferred:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", preferred))
                return preferred
            except OSError:
                pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def wait_for_server(port: int, timeout: float = 90.0) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{port}/health"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.35)
    return False


def run_server(port: int):
    import uvicorn

    from src.api.main import create_app

    config = uvicorn.Config(
        create_app(),
        host="127.0.0.1",
        port=port,
        log_level=os.getenv("HARMONIA_LOG_LEVEL")
        or os.getenv("SISTEMA_AGENTES_LOG_LEVEL", "info"),
        access_log=False,
    )
    server = uvicorn.Server(config)
    # pywebview mantiene el hilo principal; no instalar señales fuera del main.
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    return server


def log_crash() -> None:
    """Escribe el traceback junto al ejecutable aunque stderr sea None."""
    try:
        logs_dir = app_directory() / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)
        with open(logs_dir / "desktop-crash.log", "a", encoding="utf-8") as crash_file:
            crash_file.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
            traceback.print_exc(file=crash_file)
    except Exception:
        pass


def main() -> int:
    ensure_standard_streams()
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument(
        "--server-only",
        action="store_true",
        help="Arranca solo la API (sin ventana) para diagnóstico",
    )
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Abre la UI en el navegador en lugar de la ventana nativa",
    )
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    app_dir = app_directory()
    prepare_environment(app_dir)
    preferred = args.port or int(
        os.getenv("HARMONIA_PORT") or os.getenv("SISTEMA_AGENTES_PORT", "0")
    )
    port = free_port(preferred)
    url = f"http://127.0.0.1:{port}/ui/"

    server = run_server(port)
    thread = threading.Thread(target=server.run, name="harmonia-api", daemon=True)
    thread.start()

    print(f"[harmonia] {APP_NAME} · {APP_TAGLINE} -> {url}")

    if args.server_only:
        if not wait_for_server(port):
            print("[harmonia] La API no respondió a tiempo", file=sys.stderr)
            server.should_exit = True
            thread.join(timeout=5)
            return 2
        print("[harmonia] Servidor listo. Ctrl+C para salir.")
        try:
            while thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            server.should_exit = True
            thread.join(timeout=8)
        return 0

    if args.browser:
        if not wait_for_server(port):
            print("[harmonia] La API no respondió a tiempo", file=sys.stderr)
            server.should_exit = True
            thread.join(timeout=5)
            return 2
        webbrowser.open(url)
        try:
            while thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            server.should_exit = True
            thread.join(timeout=8)
        return 0

    try:
        import webview
    except Exception as exc:  # pragma: no cover - depende de Windows/WebView2
        print(f"[harmonia] pywebview no disponible: {exc}", file=sys.stderr)
        webbrowser.open(url)
        while thread.is_alive():
            time.sleep(0.5)
        server.should_exit = True
        return 0

    icon_path = bundle_directory() / "assets" / "app.ico"
    icon = str(icon_path) if icon_path.is_file() else None
    webview_storage = app_dir / "data" / "webview"
    width, height = window_size()
    window = webview.create_window(
        APP_NAME,
        html=splash_html(),
        width=width,
        height=height,
        min_size=(1000, 640),
        background_color="#08090c",
        text_select=True,
    )

    def load_ui() -> None:
        """Se ejecuta tras crear la ventana: espera la API y carga la UI."""
        if wait_for_server(port):
            try:
                window.load_url(url)
            except Exception:
                pass
        else:
            try:
                window.load_html(ERROR_HTML.replace("__PORT__", str(port)).replace("__BRAND_ICON__", brand_icon_html()))
            except Exception:
                pass

    try:
        try:
            webview.start(
                load_ui,
                gui="edgechromium",
                icon=icon,
                private_mode=False,
                storage_path=str(webview_storage),
            )
        except Exception:
            # En equipos sin WebView2, pywebview puede elegir otro backend.
            webview.start(
                load_ui,
                icon=icon,
                private_mode=False,
                storage_path=str(webview_storage),
            )
    finally:
        server.should_exit = True
        thread.join(timeout=15)

    if getattr(sys, "frozen", False):
        # pywebview/Python.NET puede tardar decenas de segundos en finalizar
        # el CLR tras cerrar la ventana. La API ya se apagó: salir de inmediato.
        try:
            sys.stdout.flush()
            sys.stderr.flush()
        except Exception:
            pass
        os._exit(0)
    return 0


if __name__ == "__main__":
    ensure_standard_streams()
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        log_crash()
        raise


