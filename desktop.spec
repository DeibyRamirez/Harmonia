# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec para el escritorio de Harmonia · Sistema Agentes.

Genera una carpeta `dist/Harmonia/` con `Harmonia.exe`.
No incluye `data/`, `.env` ni claves: esos se crean junto al ejecutable.
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).resolve()
APP_NAME = "Harmonia"

datas = [
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "agents_custom"), "agents_custom_seed"),
    (str(ROOT / "assets"), "assets"),
]

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "aiosqlite",
    "sqlalchemy.dialects.sqlite.aiosqlite",
    "greenlet",
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "clr",
    "clr_loader",
]

for package in (
    "crewai",
    "crewai_tools",
    "litellm",
    "openai",
    "anthropic",
    "httpx",
    "tiktoken",
    "tokenizers",
    "huggingface_hub",
):
    try:
        package_datas, package_binaries, package_hidden = collect_all(package)
        datas += package_datas
        hiddenimports += package_hidden
    except Exception:
        # Un proveedor opcional puede no estar instalado; no es fatal.
        pass

# tiktoken_ext es un namespace package. tiktoken lo descubre con
# pkgutil.iter_modules(), que necesita el directorio real en disco; los
# módulos dentro del PYZ no bastan y provocan:
#   ValueError: Unknown encoding cl100k_base. Plugins found: []
try:
    import tiktoken_ext

    for _path in tiktoken_ext.__path__:
        datas.append((str(_path), "tiktoken_ext"))
    hiddenimports += collect_submodules("tiktoken_ext")
except Exception:
    pass

# Los submódulos propios se importan dinámicamente en algunas rutas.
hiddenimports += collect_submodules("src")
hiddenimports += collect_submodules("webview")


a = Analysis(
    [str(ROOT / "desktop.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tests", "pytest", "pytest_asyncio", "ruff", "mypy"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "assets" / "app.ico"),
    version=str(ROOT / "desktop_version.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)
