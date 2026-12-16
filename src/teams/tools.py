"""Herramientas de construcción aisladas al workspace del proyecto.

Cada tool recibe un `Workspace` que resuelve rutas relativas y bloquea
cualquier acceso fuera de la raíz asignada (path traversal incluido).
Las salidas son texto estructurado para que el LLM y los gates puedan
interpretarlas.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

MAX_READ_CHARS = 30_000
MAX_LIST_ENTRIES = 300
MAX_SEARCH_RESULTS = 40
TEST_TIMEOUT_SECONDS = 300
TEAMS_PYTEST_INI = ".teams_pytest.ini"
_LOCAL_PYTEST_CONFIGS = ("pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini")


class WorkspaceError(RuntimeError):
    """Error de workspace (ruta fuera de la raíz, archivo inexistente...)."""


class Workspace:
    """Raíz aislada para un proyecto en ejecución."""

    def __init__(self, root: str):
        self.root = Path(root).expanduser().resolve()
        if not str(self.root).strip():
            raise WorkspaceError("La ruta del workspace no puede estar vacía")

    def ensure(self) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        return self.root

    def resolve(self, rel_path: str) -> Path:
        """Resuelve una ruta relativa y garantiza que quede dentro de la raíz."""
        raw = (rel_path or "").strip()
        if not raw:
            raise WorkspaceError("La ruta no puede estar vacía")
        p = Path(raw)
        if p.is_absolute():
            raise WorkspaceError(f"Rutas absolutas no permitidas: {raw}")
        target = (self.root / p).resolve()
        try:
            target.relative_to(self.root)
        except ValueError:
            raise WorkspaceError(f"Path traversal detectado: {raw}")
        return target


# ============================================
# Implementaciones
# ============================================
def _fmt_dir_entry(rel: Path, is_dir: bool) -> str:
    return f"{'[D]' if is_dir else '   '} {rel.as_posix()}"


def tool_make_dir(ws: Workspace, args: Dict[str, Any]) -> str:
    path = ws.resolve(str(args.get("path") or "."))
    path.mkdir(parents=True, exist_ok=True)
    return f"Directorio creado: {path.relative_to(ws.root).as_posix() or '.'}"


def tool_write_file(ws: Workspace, args: Dict[str, Any]) -> str:
    path = ws.resolve(str(args.get("path") or ""))
    content = str(args.get("content") or "")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return f"Archivo escrito: {path.relative_to(ws.root).as_posix()} ({len(content)} caracteres)"


def tool_apply_patch(ws: Workspace, args: Dict[str, Any]) -> str:
    path = ws.resolve(str(args.get("path") or ""))
    if not path.is_file():
        raise WorkspaceError(f"Archivo no encontrado: {path.relative_to(ws.root).as_posix()}")
    old = str(args.get("old") or "")
    new = str(args.get("new") or "")
    if not old:
        raise WorkspaceError("apply_patch requiere el texto 'old' a reemplazar")
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count == 0:
        raise WorkspaceError("El texto 'old' no aparece en el archivo")
    if count > 1:
        raise WorkspaceError(
            f"El texto 'old' aparece {count} veces; usa un fragmento más específico"
        )
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    return f"Parche aplicado: {path.relative_to(ws.root).as_posix()}"


def tool_read_file(ws: Workspace, args: Dict[str, Any]) -> str:
    path = ws.resolve(str(args.get("path") or ""))
    if not path.is_file():
        raise WorkspaceError(f"Archivo no encontrado: {path.relative_to(ws.root).as_posix()}")
    content = path.read_text(encoding="utf-8", errors="replace")
    if len(content) > MAX_READ_CHARS:
        content = content[:MAX_READ_CHARS] + f"\n[... truncado: {len(content) - MAX_READ_CHARS} caracteres omitidos]"
    return content


def tool_list_files(ws: Workspace, args: Dict[str, Any]) -> str:
    base = ws.resolve(str(args.get("path") or "."))
    if not base.is_dir():
        raise WorkspaceError(f"No es un directorio: {args.get('path')}")
    entries: List[str] = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(ws.root)
        if any(part in {".git", "__pycache__", ".pytest_cache", "node_modules"} for part in rel.parts):
            continue
        entries.append(_fmt_dir_entry(rel, p.is_dir()))
        if len(entries) >= MAX_LIST_ENTRIES:
            entries.append("[... listado limitado]")
            break
    return "\n".join(entries) if entries else "(vacío)"


def tool_search_files(ws: Workspace, args: Dict[str, Any]) -> str:
    query = str(args.get("query") or "").strip().lower()
    if not query:
        raise WorkspaceError("search_files requiere 'query'")
    base = ws.resolve(str(args.get("path") or "."))
    matches: List[str] = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(ws.root)
        if any(part in {".git", "__pycache__", ".pytest_cache", "node_modules"} for part in rel.parts):
            continue
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if query in text.lower():
            matches.append(rel.as_posix())
            if len(matches) >= MAX_SEARCH_RESULTS:
                break
    return "\n".join(matches) if matches else "(sin coincidencias)"


def _has_local_pytest_config(root: Path) -> bool:
    """True si el workspace define su propia configuración de pytest."""
    for name in _LOCAL_PYTEST_CONFIGS:
        path = root / name
        if not path.is_file():
            continue
        if name == "pytest.ini":
            return True
        try:
            text = path.read_text(encoding="utf-8", errors="replace").lower()
        except Exception:
            continue
        if "[tool.pytest" in text or "[tool:pytest]" in text or re.search(r"^\[pytest\]", text, re.M):
            return True
    return False


def _isolate_pytest_command(ws: Workspace, command: str) -> str:
    """Evita que pytest herede la config de un repo padre (testpaths ajeno).

    Si el workspace no tiene configuración propia y el comando es pytest sin
    `-c`/`--config-file`, se inyecta una config local mínima en el workspace.
    """
    if "pytest" not in command:
        return command
    if re.search(r"(^|\s)(-c|--config-file)(\s|=)", command):
        return command
    if _has_local_pytest_config(ws.root):
        return command
    ini_path = ws.root / TEAMS_PYTEST_INI
    if not ini_path.exists():
        ini_path.write_text(
            "[pytest]\n"
            "testpaths = .\n"
            "norecursedirs = node_modules .git .venv venv env dist build __pycache__ .pytest_cache\n",
            encoding="utf-8",
        )
    # shlex.split(posix=True) se come los backslashes de Windows: usar POSIX path
    ini_posix = ini_path.as_posix()
    flag = f'-c "{ini_posix}"' if " " in ini_posix else f"-c {ini_posix}"
    return f"{command} {flag}"


def _looks_like_pytest(command: str) -> bool:
    return "pytest" in command


def _looks_like_structured_runner(command: str) -> bool:
    """Runners cuyo output conocemos (pytest, vitest, jest, node --test)."""
    low = command.lower()
    return any(
        token in low
        for token in ("pytest", "vitest", "jest", "node --test", "npm test", "npm run test")
    )


def _count_collected(text: str) -> int:
    m = re.search(r"collected\s+(\d+)\s+items?", text)
    if m:
        return int(m.group(1))
    m = re.search(r"Tests:\s+(\d+)\s+total", text)
    if m:
        return int(m.group(1))
    m = re.search(r"Tests\s+(\d+)\s+passed\s+\((\d+)\)", text)
    if m:
        return int(m.group(2))
    m = re.search(r"^#\s*tests\s+(\d+)", text, re.M)
    if m:
        return int(m.group(1))
    return 0


def _count_passed(text: str) -> int:
    m = re.search(r"(\d+)\s+passed", text)
    if m:
        return int(m.group(1))
    m = re.search(r"^#\s*pass\s+(\d+)", text, re.M)
    return int(m.group(1)) if m else 0


def _count_failed(text: str) -> int:
    m = re.search(r"(\d+)\s+failed", text)
    if m:
        return int(m.group(1))
    m = re.search(r"^#\s*fail\s+(\d+)", text, re.M)
    return int(m.group(1)) if m else 0


def tool_run_tests(ws: Workspace, args: Dict[str, Any]) -> str:
    command = str(args.get("command") or "python -m pytest -q").strip()
    timeout = args.get("timeout")
    try:
        timeout_s = int(timeout) if timeout else int(os.getenv("TEAMS_TEST_TIMEOUT") or TEST_TIMEOUT_SECONDS)
    except (TypeError, ValueError):
        timeout_s = TEST_TIMEOUT_SECONDS
    if _looks_like_pytest(command):
        command = _isolate_pytest_command(ws, command)
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            shlex.split(command),
            cwd=ws.root,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return json.dumps(
            {"exit_code": -1, "timeout": True, "passed": 0, "failed": 0, "collected": 0, "tail": f"Timeout (> {timeout_s}s)"},
            ensure_ascii=False,
        )
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    tail = out[-4000:]
    passed = _count_passed(tail)
    failed = _count_failed(tail)
    collected = _count_collected(tail)
    if collected == 0 and (passed or failed):
        # pytest -q no imprime la línea "collected N items"
        collected = passed + failed
    # Comando genérico (no pytest/vitest/jest/npm/node test): exit_code 0 cuenta como éxito
    if collected == 0 and proc.returncode == 0 and not _looks_like_structured_runner(command):
        collected = 1
        passed = 1
    return json.dumps(
        {
            "exit_code": proc.returncode,
            "timeout": False,
            "duration_seconds": round(time.perf_counter() - started, 2),
            "passed": passed,
            "failed": failed,
            "collected": collected,
            "command": command,
            "tail": tail,
        },
        ensure_ascii=False,
    )


# ============================================
# Registro de tools
# ============================================
TOOL_SPECS: Dict[str, Dict[str, Any]] = {
    "make_dir": {
        "description": "Crea un directorio (y sus padres) dentro del proyecto.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Ruta relativa del directorio, ej. docs o src/app"}},
            "required": ["path"],
        },
        "handler": tool_make_dir,
    },
    "write_file": {
        "description": "Escribe un archivo completo dentro del proyecto. Crea directorios padre. IMPORTANTE: usa este tool una vez por cada archivo del entregable.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Ruta relativa del archivo, ej. app.py o docs/README.md"},
                "content": {"type": "string", "description": "Contenido COMPLETO del archivo en UTF-8"},
            },
            "required": ["path", "content"],
        },
        "handler": tool_write_file,
    },
    "apply_patch": {
        "description": "Reemplaza un fragmento exacto de un archivo existente por otro. Útil para corregir sin reescribir todo.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old": {"type": "string", "description": "Texto exacto a reemplazar (único en el archivo)"},
                "new": {"type": "string", "description": "Texto de reemplazo"},
            },
            "required": ["path", "old", "new"],
        },
        "handler": tool_apply_patch,
    },
    "read_file": {
        "description": "Lee el contenido de un archivo del proyecto.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
        "handler": tool_read_file,
    },
    "list_files": {
        "description": "Lista archivos y directorios del proyecto.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Subdirectorio (por defecto la raíz)"}},
            "required": [],
        },
        "handler": tool_list_files,
    },
    "search_files": {
        "description": "Busca archivos que contienen un texto (insensible a mayúsculas).",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "path": {"type": "string"}},
            "required": ["query"],
        },
        "handler": tool_search_files,
    },
    "run_tests": {
        "description": "Ejecuta las pruebas del proyecto y devuelve un JSON con exit_code, passed, failed, collected y el final de la salida. Sin pruebas (collected=0) cuenta como fallo de gate.",
        "parameters": {
            "type": "object",
            "properties": {"command": {"type": "string", "description": "Comando opcional; por defecto 'python -m pytest -q'"}},
            "required": [],
        },
        "handler": tool_run_tests,
    },
}


def get_tool_specs(names: List[str]) -> List[Dict[str, Any]]:
    specs = []
    for name in names:
        spec = TOOL_SPECS.get(name)
        if spec:
            specs.append(spec)
    return specs


def execute_tool(ws: Workspace, name: str, args: Dict[str, Any]) -> str:
    spec = TOOL_SPECS.get(name)
    if not spec:
        return f"ERROR: tool desconocida '{name}'"
    try:
        return str(spec["handler"](ws, args))
    except WorkspaceError as e:
        return f"ERROR: {e}"
    except Exception as e:  # noqa: BLE001 - el LLM necesita el error legible
        return f"ERROR: {type(e).__name__}: {e}"


def openai_tool_schema(name: str) -> Dict[str, Any]:
    spec = TOOL_SPECS[name]
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": spec["description"],
            "parameters": spec["parameters"],
        },
    }
