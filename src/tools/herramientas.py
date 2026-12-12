"""Herramientas Locales - Funciones @tool para dar capacidades reales a los agentes.

Principios:
- Single Responsibility: Cada tool hace una cosa bien
- Interface Segregation: Tools pequeñas y enfocadas
- Security: Validación de paths, timeouts, sandboxing
- Dependency Inversion: Agentes dependen de interface BaseTool, no implementación
"""
import os
import json
import inspect
import re
import subprocess
import shlex
import requests
import sqlite3
from pathlib import Path
from typing import Optional, List, Dict, Any, Union, get_type_hints
from datetime import datetime
from crewai.tools import BaseTool, tool
from crewai.tools.base_tool import Tool
from pydantic import Field, create_model
from loguru import logger

from src.config.settings import settings
from src.core.exceptions import ToolExecutionError, ToolValidationError
from src.tools.service_tools import SERVICE_TOOLS

# Límites de contexto: en CPU, respuestas enormes (HTML, archivos) ralentizan
# brutalmente cada iteración del agente. Truncamos con aviso explícito.
MAX_HTTP_RESPONSE_CHARS = 8_000
MAX_READ_FILE_CHARS = 50_000


def _truncate(text: str, limit: int, label: str) -> str:
    """Trunca texto a `limit` chars con marcador si excede."""
    if len(text) <= limit:
        return text
    return (
        text[:limit]
        + f"\n\n[... {label} truncado: {len(text) - limit} caracteres omitidos de {len(text)} totales ...]"
    )


# ============================================
# Base Tool Classes (para tools complejas con estado)
# ============================================
class FileSystemTool(BaseTool):
    """Helper base para operaciones de filesystem con validación de seguridad.

    NOTA: es una clase auxiliar (resolución de paths), NO una tool ejecutable.
    `_run` se implementa solo para permitir instanciarla (BaseTool es abstracta);
    las tools reales son las funciones @tool (read_file, write_file, ...).
    """
    name: str = "filesystem"
    description: str = "Operaciones seguras de sistema de archivos (leer, escribir, listar)"
    root_path: Path = Field(default_factory=lambda: Path(settings.mcp_filesystem_path).resolve())

    def _run(self, *args, **kwargs):  # type: ignore[override]
        raise NotImplementedError("FileSystemTool es un helper; usa las tools @tool")

    def _resolve_path(self, path: str) -> Path:
        """Resuelve y valida path (previene path traversal)."""
        target = (self.root_path / path).resolve()
        if not target.is_relative_to(self.root_path):
            raise ToolValidationError(
                f"Path traversal detectado: {path}",
                details={"requested": path, "root": str(self.root_path)}
            )
        return target


class ShellTool(BaseTool):
    """Helper base para ejecución de comandos shell con sandboxing.

    NOTA: clase auxiliar (validación de comandos/workdir), no tool ejecutable.
    """
    name: str = "shell"
    description: str = "Ejecuta comandos shell de forma segura (allowlist, timeout, no shell=True)"
    allowed_commands: List[str] = Field(default_factory=lambda: [
        "ls", "cat", "head", "tail", "grep", "find", "wc",
        "git", "python", "pip", "npm", "docker", "kubectl",
        "pytest", "ruff", "mypy", "black", "isort",
    ])
    timeout: int = Field(default=60)
    workdir: Path = Field(default_factory=lambda: Path(settings.mcp_filesystem_path).resolve())

    def _run(self, *args, **kwargs):  # type: ignore[override]
        raise NotImplementedError("ShellTool es un helper; usa la tool run_command")

    def _validate_command(self, cmd: str) -> List[str]:
        """Valida comando contra allowlist y retorna args parseados."""
        parts = shlex.split(cmd)
        if not parts:
            raise ToolValidationError("Comando vacío")

        base_cmd = parts[0]
        # Resolver el nombre base también para rutas absolutas/relativas:
        # /usr/bin/ls, C:\...\python.exe y ./venv/Scripts/python.exe deben
        # validarse contra la allowlist, no aceptarse por empezar con / o ./
        name = re.split(r"[\\/]", base_cmd)[-1].lower()
        for suffix in (".exe", ".cmd", ".bat", ".ps1"):
            if name.endswith(suffix):
                name = name[: -len(suffix)]
                break
        if name.startswith("python3"):
            name = "python"
        elif name.startswith("pip3"):
            name = "pip"
        if name not in self.allowed_commands:
            raise ToolValidationError(
                f"Comando no permitido: {base_cmd}",
                details={"allowed": self.allowed_commands},
            )
        return parts


# ============================================
# Filesystem Tools (@tool functions)
# ============================================
@tool("read_file")
def read_file(path: str, encoding: str = "utf-8") -> str:
    """Lee el contenido de un archivo de texto.

    Args:
        path: Ruta relativa al archivo (desde root del proyecto)
        encoding: Codificación del archivo (default: utf-8)

    Returns:
        Contenido del archivo como string
    """
    try:
        fs_tool = FileSystemTool()
        target = fs_tool._resolve_path(path)

        if not target.exists():
            raise ToolExecutionError(f"Archivo no encontrado: {path}")
        if not target.is_file():
            raise ToolExecutionError(f"No es un archivo: {path}")

        # Límite de tamaño para seguridad (10MB)
        if target.stat().st_size > 10 * 1024 * 1024:
            raise ToolExecutionError(f"Archivo demasiado grande: {target.stat().st_size} bytes")

        content = target.read_text(encoding=encoding)
        logger.debug(f"read_file: {path} ({len(content)} chars)")
        return _truncate(content, MAX_READ_FILE_CHARS, "contenido")
    except ToolValidationError:
        raise
    except Exception as e:
        raise ToolExecutionError(f"Error leyendo archivo: {e}")


@tool("write_file")
def write_file(path: str, content: str, encoding: str = "utf-8", create_dirs: bool = True) -> str:
    """Escribe contenido a un archivo (crea directorios si no existen).

    Args:
        path: Ruta relativa al archivo
        content: Contenido a escribir
        encoding: Codificación (default: utf-8)
        create_dirs: Crear directorios padre si no existen

    Returns:
        Confirmación con bytes escritos
    """
    try:
        fs_tool = FileSystemTool()
        target = fs_tool._resolve_path(path)

        if create_dirs:
            target.parent.mkdir(parents=True, exist_ok=True)

        bytes_written = target.write_text(content, encoding=encoding)
        logger.debug(f"write_file: {path} ({bytes_written} bytes)")
        return f"Archivo escrito: {path} ({bytes_written} bytes)"
    except ToolValidationError:
        raise
    except Exception as e:
        raise ToolExecutionError(f"Error escribiendo archivo: {e}")


@tool("list_files")
def list_files(path: str = ".", pattern: str = "*", recursive: bool = False) -> str:
    """Lista archivos en un directorio.

    Args:
        path: Directorio a listar (relativo al root)
        pattern: Patrón glob (default: *)
        recursive: Buscar recursivamente

    Returns:
        Lista de archivos en formato JSON
    """
    try:
        fs_tool = FileSystemTool()
        target = fs_tool._resolve_path(path)

        if not target.exists():
            raise ToolExecutionError(f"Directorio no encontrado: {path}")
        if not target.is_dir():
            raise ToolExecutionError(f"No es un directorio: {path}")

        if recursive:
            files = list(target.rglob(pattern))
        else:
            files = list(target.glob(pattern))

        result = []
        for f in files[:500]:  # Límite de 500 archivos
            rel = f.relative_to(fs_tool.root_path)
            result.append({
                "path": str(rel),
                "name": f.name,
                "is_dir": f.is_dir(),
                "size": f.stat().st_size if f.is_file() else None,
                "modified": datetime.fromtimestamp(f.stat().st_mtime).isoformat(),
            })

        return json.dumps(result, indent=2, ensure_ascii=False)
    except ToolValidationError:
        raise
    except Exception as e:
        raise ToolExecutionError(f"Error listando archivos: {e}")


@tool("delete_file")
def delete_file(path: str) -> str:
    """Elimina un archivo (con confirmación implícita - usar con cuidado).

    Args:
        path: Ruta relativa al archivo

    Returns:
        Confirmación de eliminación
    """
    try:
        fs_tool = FileSystemTool()
        target = fs_tool._resolve_path(path)

        if not target.exists():
            raise ToolExecutionError(f"Archivo no encontrado: {path}")
        if target.is_dir():
            raise ToolExecutionError(f"Es un directorio, usa delete_directory: {path}")

        target.unlink()
        logger.warning(f"delete_file: {path}")
        return f"Archivo eliminado: {path}"
    except ToolValidationError:
        raise
    except Exception as e:
        raise ToolExecutionError(f"Error eliminando archivo: {e}")


# ============================================
# Shell Tools
# ============================================
@tool("run_command")
def run_command(command: str, timeout: int = 60, workdir: Optional[str] = None) -> str:
    """Ejecuta un comando shell de forma segura.

    Args:
        command: Comando a ejecutar (ej: "ls -la", "python script.py")
        timeout: Timeout en segundos (default: 60, max: 300)
        workdir: Directorio de trabajo (relativo al root, default: root)

    Returns:
        Output combinado (stdout + stderr) del comando
    """
    try:
        shell_tool = ShellTool()
        args = shell_tool._validate_command(command)

        # Validar timeout
        timeout = min(max(timeout, 1), 300)

        # Resolver workdir
        if workdir:
            cwd = (shell_tool.workdir / workdir).resolve()
            if not cwd.is_relative_to(shell_tool.workdir):
                raise ToolValidationError(f"workdir fuera de bounds: {workdir}")
        else:
            cwd = shell_tool.workdir

        logger.debug(f"run_command: {' '.join(args)} (cwd={cwd})")

        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
        )

        output = result.stdout
        if result.stderr:
            output += f"\n--- STDERR ---\n{result.stderr}"
        if result.returncode != 0:
            output += f"\n--- EXIT CODE: {result.returncode} ---"

        return output

    except subprocess.TimeoutExpired:
        raise ToolExecutionError(f"Comando timeout (> {timeout}s)")
    except ToolValidationError:
        raise
    except Exception as e:
        raise ToolExecutionError(f"Error ejecutando comando: {e}")


@tool("run_python")
def run_python(code: str, timeout: int = 30) -> str:
    """Ejecuta código Python inline y captura output.

    ADVERTENCIA: no es un sandbox. El código corre con los privilegios del
    usuario y la lista de patrones bloqueados es una barrera básica, no una
    garantía. Usa esta tool solo con agentes/prompts de confianza.

    Args:
        code: Código Python a ejecutar
        timeout: Timeout en segundos

    Returns:
        Output del script (stdout + stderr)
    """
    # Sanitización básica - no permitir imports peligrosos
    dangerous = ["import os", "import sys", "import subprocess", "import shutil",
                 "__import__", "eval(", "exec(", "open(", "compile("]
    for d in dangerous:
        if d in code:
            raise ToolValidationError(f"Código no permitido: contiene '{d}'")

    # Escribir a archivo temporal y ejecutar
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
        f.write(code)
        temp_path = f.name

    try:
        # Las tools decoradas son objetos Tool (no callables): usar .func
        return run_command.func(f"python {temp_path}", timeout=timeout)
    finally:
        try:
            os.unlink(temp_path)
        except Exception:
            pass


# ============================================
# HTTP Tools
# ============================================
@tool("http_get")
def http_get(url: str, headers: Optional[Dict[str, str]] = None, timeout: int = 30) -> str:
    """Realiza petición HTTP GET.

    Args:
        url: URL completa
        headers: Headers opcionales (dict)
        timeout: Timeout en segundos

    Returns:
        Response body como texto
    """
    try:
        # Validación básica de URL
        if not url.startswith(("http://", "https://")):
            raise ToolValidationError("URL debe empezar con http:// o https://")

        # Headers por defecto
        default_headers = {
            "User-Agent": "Harmonia/0.1.0 (Sistema Agentes)",
            "Accept": "application/json, text/plain, */*",
        }
        if headers:
            default_headers.update(headers)

        response = requests.get(url, headers=default_headers, timeout=timeout)
        response.raise_for_status()

        logger.debug(f"http_get: {url} -> {response.status_code}")
        return _truncate(response.text, MAX_HTTP_RESPONSE_CHARS, "respuesta HTTP")

    except requests.Timeout:
        raise ToolExecutionError(f"HTTP timeout (> {timeout}s)")
    except requests.RequestException as e:
        raise ToolExecutionError(f"Error HTTP: {e}")
    except ToolValidationError:
        raise


@tool("http_post")
def http_post(
    url: str,
    json_data: Optional[Dict[str, Any]] = None,
    data: Optional[str] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 30,
) -> str:
    """Realiza petición HTTP POST.

    Args:
        url: URL completa
        json_data: Dict para enviar como JSON
        data: String para enviar como body raw
        headers: Headers opcionales
        timeout: Timeout en segundos

    Returns:
        Response body como texto
    """
    try:
        if not url.startswith(("http://", "https://")):
            raise ToolValidationError("URL debe empezar con http:// o https://")

        default_headers = {
            "User-Agent": "Harmonia/0.1.0",
            "Accept": "application/json, text/plain, */*",
        }
        if headers:
            default_headers.update(headers)

        if json_data is not None:
            default_headers.setdefault("Content-Type", "application/json")
            response = requests.post(url, json=json_data, headers=default_headers, timeout=timeout)
        elif data is not None:
            response = requests.post(url, data=data, headers=default_headers, timeout=timeout)
        else:
            response = requests.post(url, headers=default_headers, timeout=timeout)

        response.raise_for_status()
        logger.debug(f"http_post: {url} -> {response.status_code}")
        return _truncate(response.text, MAX_HTTP_RESPONSE_CHARS, "respuesta HTTP")

    except requests.Timeout:
        raise ToolExecutionError(f"HTTP timeout (> {timeout}s)")
    except requests.RequestException as e:
        raise ToolExecutionError(f"Error HTTP: {e}")
    except ToolValidationError:
        raise


# ============================================
# Database Tools (SQLite)
# ============================================
@tool("sqlite_query")
def sqlite_query(query: str, params: Optional[List[Any]] = None, db_path: Optional[str] = None) -> str:
    """Ejecuta query SELECT en SQLite.

    Args:
        query: Query SQL completa como string plano (ej: "SELECT * FROM users WHERE id=1")
        params: Lista opcional de parámetros para query parameterizada (ej: [1, "test"])
        db_path: Path opcional a BD (default: BD del sistema)

    Returns:
        Resultados en formato JSON

    IMPORTANTE: Pasa query como string plano, NO como objeto JSON anidado.
    Ejemplo correcto: {"query": "SELECT * FROM users", "params": null, "db_path": null}
    """
    try:
        # Validación: solo SELECT
        query_stripped = query.strip().upper()
        if not query_stripped.startswith("SELECT"):
            raise ToolValidationError("Solo queries SELECT permitidas")

        # Palabras prohibidas
        forbidden = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "CREATE", "TRUNCATE"]
        for word in forbidden:
            if word in query_stripped:
                raise ToolValidationError(f"Palabra prohibida en query: {word}")

        db_file = db_path or settings.mcp_sqlite_db_path
        if not os.path.exists(db_file):
            raise ToolExecutionError(f"Base de datos no encontrada: {db_file}")

        conn = sqlite3.connect(db_file)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        if params:
            cursor.execute(query, params)
        else:
            cursor.execute(query)

        rows = cursor.fetchall()
        result = [dict(row) for row in rows]

        conn.close()
        logger.debug(f"sqlite_query: {len(rows)} rows")
        return json.dumps(result, indent=2, ensure_ascii=False)

    except ToolValidationError:
        raise
    except sqlite3.Error as e:
        raise ToolExecutionError(f"Error SQLite: {e}")
    except Exception as e:
        raise ToolExecutionError(f"Error ejecutando query: {e}")


@tool("sqlite_schema")
def sqlite_schema(table: Optional[str] = None, db_path: Optional[str] = None) -> str:
    """Obtiene esquema de base de datos SQLite.

    Args:
        table: Nombre de tabla específica (None = todas las tablas)
        db_path: Path opcional a BD

    Returns:
        Esquema en formato JSON

    IMPORTANTE: Pasa parámetros como valores planos, no como objetos anidados.
    Ejemplo: {"table": "users", "db_path": null}
    """
    try:
        db_file = db_path or settings.mcp_sqlite_db_path
        if not os.path.exists(db_file):
            raise ToolExecutionError(f"Base de datos no encontrada: {db_file}")

        conn = sqlite3.connect(db_file)
        cursor = conn.cursor()

        if table:
            cursor.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?",
                (table,)
            )
        else:
            cursor.execute("SELECT name, sql FROM sqlite_master WHERE type='table'")

        rows = cursor.fetchall()
        conn.close()

        result = {}
        for row in rows:
            if table:
                result[table] = row[0]
            else:
                result[row[0]] = row[1]

        return json.dumps(result, indent=2, ensure_ascii=False)

    except sqlite3.Error as e:
        raise ToolExecutionError(f"Error SQLite: {e}")
    except Exception as e:
        raise ToolExecutionError(f"Error obteniendo schema: {e}")


# ============================================
# Git Tools
# ============================================
@tool("git_status")
def git_status(repo_path: Optional[str] = None) -> str:
    """Obtiene status de repositorio Git."""
    path = repo_path or settings.mcp_git_repo_path
    return run_command.func("git status --porcelain", workdir=path)


@tool("git_diff")
def git_diff(repo_path: Optional[str] = None, staged: bool = False) -> str:
    """Obtiene diff de cambios."""
    path = repo_path or settings.mcp_git_repo_path
    cmd = "git diff --cached" if staged else "git diff"
    return run_command.func(cmd, workdir=path)


@tool("git_log")
def git_log(limit: int = 10, repo_path: Optional[str] = None) -> str:
    """Obtiene log de commits recientes."""
    path = repo_path or settings.mcp_git_repo_path
    return run_command.func(f"git log --oneline -{limit}", workdir=path)


@tool("git_branch")
def git_branch(repo_path: Optional[str] = None) -> str:
    """Lista ramas del repositorio."""
    path = repo_path or settings.mcp_git_repo_path
    return run_command.func("git branch -a", workdir=path)


# ============================================
# Utility Tools
# ============================================
@tool("json_parse")
def json_parse(json_string: str) -> str:
    """Parsea y valida JSON, retorna pretty-printed."""
    try:
        parsed = json.loads(json_string)
        return json.dumps(parsed, indent=2, ensure_ascii=False)
    except json.JSONDecodeError as e:
        raise ToolExecutionError(f"JSON inválido: {e}")


@tool("current_datetime")
def current_datetime(format: str = "%Y-%m-%d %H:%M:%S") -> str:
    """Retorna fecha/hora actual formateada."""
    return datetime.now().strftime(format)


@tool("uuid_generate")
def uuid_generate() -> str:
    """Genera UUID v4."""
    import uuid
    return str(uuid.uuid4())


# ============================================
# Fix de Schemas: @tool de CrewAI 0.80 pierde defaults
# ============================================
# El decorador `crewai.tools.tool` construye args_schema solo con __annotations__,
# sin default values -> TODOS los parámetros quedan "required". Para tools con
# parámetros opcionales (headers, timeout, encoding...) esto rompe las llamadas
# del agente ("Field required"). Reconstruimos el schema desde el signature real.
def _rebuild_tool_schema(tool_obj: BaseTool) -> None:
    """Reconstruye args_schema conservando valores por defecto del signature."""
    func = tool_obj.func
    sig = inspect.signature(func)
    try:
        hints = get_type_hints(func)
    except Exception:
        hints = {}

    fields: Dict[str, Any] = {}
    for pname, param in sig.parameters.items():
        if pname == "self":
            continue
        annotation = hints.get(pname, param.annotation)
        if param.default is inspect.Parameter.empty:
            fields[pname] = (annotation, ...)
        else:
            fields[pname] = (annotation, param.default)

    if not fields:
        return

    tool_obj.args_schema = create_model(f"{tool_obj.name.title()}Args", **fields)
    tool_obj.description = func.__doc__ or ""
    tool_obj._generate_description()


def _apply_tool_schema_fixes() -> None:
    """Aplica el fix a todas las tools @tool del módulo (una vez al importar)."""
    fixed = 0
    for obj in list(globals().values()):
        if isinstance(obj, BaseTool) and getattr(obj, "func", None) is not None:
            _rebuild_tool_schema(obj)
            fixed += 1
    logger.debug(f"Tool schema fix aplicado a {fixed} tools")


_apply_tool_schema_fixes()


# ============================================
# Tool Registry (para descubrimiento dinámico)
# ============================================
TOOL_REGISTRY: Dict[str, Dict[str, Any]] = {
    # Filesystem
    "read_file": {"name": "read_file", "category": "filesystem", "description": "Leer archivo de texto"},
    "write_file": {"name": "write_file", "category": "filesystem", "description": "Escribir archivo"},
    "list_files": {"name": "list_files", "category": "filesystem", "description": "Listar directorio"},
    "delete_file": {"name": "delete_file", "category": "filesystem", "description": "Eliminar archivo"},

    # Shell
    "run_command": {"name": "run_command", "category": "shell", "description": "Ejecutar comando shell"},
    "run_python": {"name": "run_python", "category": "shell", "description": "Ejecutar Python inline"},

    # HTTP
    "http_get": {"name": "http_get", "category": "http", "description": "HTTP GET request"},
    "http_post": {"name": "http_post", "category": "http", "description": "HTTP POST request"},

    # Database
    "sqlite_query": {"name": "sqlite_query", "category": "database", "description": "Query SQLite SELECT"},
    "sqlite_schema": {"name": "sqlite_schema", "category": "database", "description": "Esquema SQLite"},

    # Git
    "git_status": {"name": "git_status", "category": "git", "description": "Git status"},
    "git_diff": {"name": "git_diff", "category": "git", "description": "Git diff"},
    "git_log": {"name": "git_log", "category": "git", "description": "Git log"},
    "git_branch": {"name": "git_branch", "category": "git", "description": "Git branches"},

    # Utils
    "json_parse": {"name": "json_parse", "category": "utils", "description": "Parsear JSON"},
    "current_datetime": {"name": "current_datetime", "category": "utils", "description": "Fecha/hora actual"},
    "uuid_generate": {"name": "uuid_generate", "category": "utils", "description": "Generar UUID"},
}

# Integraciones externas (Drive, Figma, Canva y REST custom)
_SERVICE_DESCRIPTIONS = {
    "service_connections": "Listar conexiones externas habilitadas",
    "service_request": "Petición HTTP autenticada a una conexión",
    "drive_list_files": "Listar archivos de Google Drive",
    "drive_get_file": "Metadatos de un archivo de Drive",
    "figma_get_file": "Leer la estructura de un archivo de Figma",
    "figma_list_comments": "Listar comentarios de un archivo de Figma",
    "canva_list_designs": "Listar diseños de Canva",
    "canva_get_design": "Metadatos de un diseño de Canva",
}
for _name, _tool_obj in SERVICE_TOOLS.items():
    _rebuild_tool_schema(_tool_obj)
    TOOL_REGISTRY.setdefault(
        _name,
        {
            "name": _name,
            "category": "integrations",
            "description": _SERVICE_DESCRIPTIONS.get(
                _name, "Integración externa"
            ),
        },
    )


class ObservedTool(Tool):
    """Tool con observabilidad: publica `tool.completed`/`tool.error` al bus.

    Se usa una subclase (no monkeypatch) para que las métricas Prometheus
    (tool_calls_total) se alimenten en ejecuciones reales sin acoplar las
    tools a Prometheus.
    """

    def _run(self, *args, **kwargs):  # type: ignore[override]
        import time as _time

        from src.core.message_bus import Topics, message_bus

        started = _time.time()
        try:
            result = self.func(*args, **kwargs)
            message_bus.publish_sync(Topics.TOOL_COMPLETED, {
                "tool": self.name,
                "status": "success",
                "duration_ms": int((_time.time() - started) * 1000),
            })
            return result
        except Exception as e:
            message_bus.publish_sync(Topics.TOOL_ERROR, {
                "tool": self.name,
                "status": "error",
                "error": str(e)[:300],
                "duration_ms": int((_time.time() - started) * 1000),
            })
            raise


def _observe_tool(tool_obj: BaseTool) -> BaseTool:
    """Envuelve una tool en ObservedTool preservando nombre/schema/docstring."""
    func = getattr(tool_obj, "func", None)
    if func is None or tool_obj.name.startswith("mcp_"):
        return tool_obj

    return ObservedTool(
        name=tool_obj.name,
        description=func.__doc__ or tool_obj.description,
        func=func,
        args_schema=tool_obj.args_schema,
    )


# Mapeo nombre -> función tool (a nivel de módulo para reutilización)
TOOL_FUNCTIONS: Dict[str, BaseTool] = {
    "read_file": read_file,
    "write_file": write_file,
    "list_files": list_files,
    "delete_file": delete_file,
    "run_command": run_command,
    "run_python": run_python,
    "http_get": http_get,
    "http_post": http_post,
    "sqlite_query": sqlite_query,
    "sqlite_schema": sqlite_schema,
    "git_status": git_status,
    "git_diff": git_diff,
    "git_log": git_log,
    "git_branch": git_branch,
    "json_parse": json_parse,
    "current_datetime": current_datetime,
    "uuid_generate": uuid_generate,
    **SERVICE_TOOLS,
}


def get_available_tools(tool_names: Optional[List[str]] = None) -> List[BaseTool]:
    """Obtiene instancias de tools por nombre (para inyección en agentes).

    Args:
        tool_names: Lista de nombres de tools (None = todas disponibles)

    Returns:
        Lista de instancias BaseTool instrumentadas (ObservedTool)
    """
    if tool_names is None:
        tool_names = list(TOOL_FUNCTIONS.keys())

    tools = []
    for name in tool_names:
        if name in TOOL_FUNCTIONS:
            tools.append(_observe_tool(TOOL_FUNCTIONS[name]))
        else:
            logger.warning(f"Tool no encontrada: {name}")

    return tools


def list_available_tools(category: Optional[str] = None) -> List[Dict[str, Any]]:
    """Lista tools disponibles con metadata (para UI/discovery)."""
    tools = list(TOOL_REGISTRY.values())
    if category:
        tools = [t for t in tools if t["category"] == category]
    return tools

