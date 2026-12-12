"""MCP Client - conexión, descubrimiento y ejecución de servidores MCP.

Soporta:
- stdio (proceso local, normalmente `npx`)
- Streamable HTTP (POST JSON-RPC + respuesta JSON/SSE)
- SSE legado (GET event-stream + POST a endpoint)

El cliente mantiene una sesión por servidor, descubre tools al conectar y
persiste los servidores registrados en `data/mcp_servers.json`.
"""
from __future__ import annotations

import asyncio
import json
import os
import queue
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import httpx
from loguru import logger

from src.config.settings import settings
from src.core.exceptions import (
    MCPConnectionError,
    MCPToolCallError,
    MCPToolDiscoveryError,
)
from src.core.message_bus import message_bus, Topics
from src.tools.mcp_store import (
    delete_server as delete_persisted_server,
    load_servers,
    save_servers,
    servers_path,
)

MCP_PROTOCOL_VERSION = "2024-11-05"
MASK = "••••••••"
SENSITIVE_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "AUTH", "COOKIE")


def is_sensitive_name(name: str) -> bool:
    upper = name.upper()
    return any(marker in upper for marker in SENSITIVE_MARKERS)


def mask_mapping(values: Dict[str, str]) -> Dict[str, str]:
    """Enmascara valores sensibles para la API/UI."""
    return {
        key: (MASK if is_sensitive_name(key) and value else value)
        for key, value in values.items()
    }


def merge_masked_mapping(
    incoming: Dict[str, str], existing: Dict[str, str]
) -> Dict[str, str]:
    """Conserva secretos enmascarados que el usuario no modificó."""
    merged = dict(incoming)
    for key, value in incoming.items():
        if value == MASK and key in existing:
            merged[key] = existing[key]
    return merged


def normalize_transport(value: str) -> str:
    transport = (value or "stdio").strip().lower().replace("-", "_")
    if transport in ("streamable_http", "streamablehttp", "http"):
        return "http"
    if transport in ("sse",):
        return "sse"
    return "stdio"


@dataclass
class MCPServerConfig:
    """Configuración de un servidor MCP."""

    name: str
    command: str = ""
    args: List[str] = field(default_factory=list)
    env: Dict[str, str] = field(default_factory=dict)
    headers: Dict[str, str] = field(default_factory=dict)
    transport: str = "stdio"
    url: Optional[str] = None
    enabled: bool = True
    auto_start: bool = True
    timeout: int = 30

    def normalized_transport(self) -> str:
        return normalize_transport(self.transport)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "command": self.command,
            "args": list(self.args),
            "env": dict(self.env),
            "headers": dict(self.headers),
            "transport": self.normalized_transport(),
            "url": self.url,
            "enabled": self.enabled,
            "auto_start": self.auto_start,
            "timeout": self.timeout,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MCPServerConfig":
        allowed = {
            "name",
            "command",
            "args",
            "env",
            "headers",
            "transport",
            "url",
            "enabled",
            "auto_start",
            "timeout",
        }
        values = {key: data[key] for key in allowed if key in data}
        values["name"] = str(values.get("name", "")).strip()
        values["args"] = [str(item) for item in values.get("args", [])]
        values["env"] = {
            str(k): str(v) for k, v in (values.get("env") or {}).items()
        }
        values["headers"] = {
            str(k): str(v) for k, v in (values.get("headers") or {}).items()
        }
        values["transport"] = normalize_transport(str(values.get("transport", "stdio")))
        values["timeout"] = max(5, int(values.get("timeout", 30)))
        return cls(**values)


@dataclass
class MCPToolSpec:
    """Especificación de una tool descubierta."""

    name: str
    description: str
    input_schema: Dict[str, Any]
    server_name: str
    server_command: str


# ============================================
# Transportes
# ============================================
class _StdioTransport:
    """Transporte stdio con lector en hilo para no bloquear."""

    def __init__(self, config: MCPServerConfig):
        self.config = config
        self._queue: "queue.Queue[Optional[str]]" = queue.Queue()
        self._lock = threading.Lock()
        self._closed = False

        cmd = self._build_command(config.command, config.args)
        env = os.environ.copy()
        env.update(config.env)

        logger.info("Starting MCP server: {} -> {}", config.name, " ".join(cmd))
        try:
            self.process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except OSError as exc:
            raise MCPConnectionError(
                f"No se pudo iniciar '{config.command}': {exc}"
            ) from exc

        self._stdout_thread = threading.Thread(
            target=self._read_stdout, name=f"mcp-stdout-{config.name}", daemon=True
        )
        self._stderr_thread = threading.Thread(
            target=self._read_stderr, name=f"mcp-stderr-{config.name}", daemon=True
        )
        self._stdout_thread.start()
        self._stderr_thread.start()

    @staticmethod
    def _build_command(command: str, args: List[str]) -> List[str]:
        """Resuelve el ejecutable y envuelve .cmd/.bat en Windows."""
        resolved = shutil.which(command) or command
        if os.name == "nt" and resolved.lower().endswith((".cmd", ".bat")):
            return [os.environ.get("COMSPEC", "cmd.exe"), "/c", resolved, *args]
        return [resolved, *args]

    def _read_stdout(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._queue.put(line.rstrip("\r\n"))
        self._queue.put(None)

    def _read_stderr(self) -> None:
        assert self.process.stderr is not None
        for line in self.process.stderr:
            text = line.rstrip()
            if text:
                logger.debug("MCP[{}] stderr: {}", self.config.name, text[:500])

    def _write(self, payload: Dict[str, Any]) -> None:
        if self.process.poll() is not None:
            raise MCPConnectionError(
                f"El servidor MCP '{self.config.name}' terminó con código "
                f"{self.process.returncode}"
            )
        assert self.process.stdin is not None
        try:
            self.process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise MCPConnectionError(
                f"No se pudo escribir al servidor '{self.config.name}': {exc}"
            ) from exc

    def request(self, payload: Dict[str, Any], timeout: Optional[float] = None) -> Any:
        with self._lock:
            self._write(payload)
            deadline = time.time() + (timeout or self.config.timeout)
            expected_id = payload.get("id")
            while True:
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise MCPConnectionError(
                        f"Timeout esperando respuesta de '{self.config.name}'"
                    )
                try:
                    line = self._queue.get(timeout=remaining)
                except queue.Empty as exc:
                    raise MCPConnectionError(
                        f"Timeout esperando respuesta de '{self.config.name}'"
                    ) from exc

                if line is None:
                    raise MCPConnectionError(
                        f"El servidor MCP '{self.config.name}' cerró stdout"
                    )
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    # Algunos servidores escriben logs en stdout.
                    continue

                if not isinstance(message, dict):
                    continue
                if expected_id is not None and message.get("id") != expected_id:
                    continue
                if "error" in message:
                    raise MCPToolCallError(
                        f"MCP error en '{self.config.name}': {message['error']}"
                    )
                return message.get("result")

    def notify(self, payload: Dict[str, Any]) -> None:
        with self._lock:
            self._write(payload)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self.process.stdin:
                self.process.stdin.close()
        except OSError:
            pass
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    pass


class _HttpTransport:
    """Transporte Streamable HTTP (JSON-RPC por POST)."""

    def __init__(self, config: MCPServerConfig):
        if not config.url:
            raise MCPConnectionError("El transporte HTTP necesita una URL")
        self.config = config
        self.url = config.url
        self.session_id: Optional[str] = None
        self.client = httpx.Client(
            timeout=httpx.Timeout(config.timeout),
            follow_redirects=True,
        )

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
            **self.config.headers,
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        return headers

    def _post(self, payload: Dict[str, Any]) -> Any:
        try:
            response = self.client.post(self.url, json=payload, headers=self._headers())
        except httpx.HTTPError as exc:
            raise MCPConnectionError(
                f"No se pudo conectar a '{self.config.name}': {exc}"
            ) from exc

        session_id = response.headers.get("mcp-session-id")
        if session_id:
            self.session_id = session_id

        if response.status_code >= 400:
            detail = response.text[:800]
            raise MCPConnectionError(
                f"HTTP {response.status_code} de '{self.config.name}': {detail}"
            )
        if not response.content:
            return None

        content_type = response.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            return self._parse_sse(response.text, payload.get("id"))
        try:
            return response.json()
        except ValueError as exc:
            raise MCPConnectionError(
                f"Respuesta no JSON de '{self.config.name}': {response.text[:300]}"
            ) from exc

    @staticmethod
    def _parse_sse(text: str, expected_id: Any) -> Any:
        event_data: List[str] = []
        messages: List[Any] = []
        for line in text.splitlines() + [""]:
            if line == "":
                if event_data:
                    raw = "\n".join(event_data)
                    event_data = []
                    try:
                        messages.append(json.loads(raw))
                    except json.JSONDecodeError:
                        continue
                continue
            if line.startswith("data:"):
                event_data.append(line[5:].lstrip())
        for message in messages:
            if not isinstance(message, dict):
                continue
            if expected_id is not None and message.get("id") not in (None, expected_id):
                continue
            if "error" in message:
                raise MCPToolCallError(f"MCP error: {message['error']}")
            if "result" in message:
                return message
        return messages[-1] if messages else None

    def request(self, payload: Dict[str, Any], timeout: Optional[float] = None) -> Any:
        deadlined = time.time() + (timeout or self.config.timeout)
        message = self._post(payload)
        if message is None:
            raise MCPConnectionError(
                f"'{self.config.name}' no devolvió respuesta para {payload.get('method')}"
            )
        if time.time() > deadlined:
            raise MCPConnectionError(f"Timeout en '{self.config.name}'")
        if not isinstance(message, dict):
            raise MCPConnectionError("Respuesta MCP inválida")
        if "error" in message:
            raise MCPToolCallError(f"MCP error: {message['error']}")
        return message.get("result")

    def notify(self, payload: Dict[str, Any]) -> None:
        self._post(payload)

    def close(self) -> None:
        self.client.close()


class _SseTransport:
    """Transporte SSE legado: GET event-stream + POST a endpoint."""

    def __init__(self, config: MCPServerConfig):
        if not config.url:
            raise MCPConnectionError("El transporte SSE necesita una URL")
        self.config = config
        self.url = config.url
        self.endpoint: Optional[str] = None
        self.client = httpx.Client(timeout=httpx.Timeout(config.timeout))
        self._stream_cm = None
        self._response = None
        self._lines = None
        self._lock = threading.Lock()
        self._connect()

    def _connect(self) -> None:
        try:
            self._stream_cm = self.client.stream(
                "GET",
                self.url,
                headers={
                    "Accept": "text/event-stream",
                    **self.config.headers,
                },
            )
            self._response = self._stream_cm.__enter__()
            self._response.raise_for_status()
            self._lines = self._response.iter_lines()
        except httpx.HTTPError as exc:
            self.close()
            raise MCPConnectionError(
                f"No se pudo abrir SSE de '{self.config.name}': {exc}"
            ) from exc

        deadline = time.time() + self.config.timeout
        while time.time() < deadline:
            event, data = self._next_event(deadline - time.time())
            if event == "endpoint" and data:
                self.endpoint = urljoin(self.url, data)
                logger.debug("MCP SSE endpoint {} -> {}", self.config.name, self.endpoint)
                return
        self.close()
        raise MCPConnectionError(
            f"El servidor SSE '{self.config.name}' no envió evento endpoint"
        )

    def _next_event(self, timeout: float) -> tuple[str, str]:
        if self._lines is None:
            raise MCPConnectionError("Stream SSE cerrado")
        event = "message"
        data: List[str] = []
        started = time.time()
        while time.time() - started < timeout:
            try:
                raw = next(self._lines)
            except StopIteration as exc:
                raise MCPConnectionError("El stream SSE terminó") from exc
            except httpx.HTTPError as exc:
                raise MCPConnectionError(f"Error leyendo SSE: {exc}") from exc
            line = raw.decode() if isinstance(raw, bytes) else raw
            line = line.rstrip("\r")
            if line == "":
                if data:
                    return event, "\n".join(data)
                event = "message"
                data = []
                continue
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].lstrip())
        raise MCPConnectionError("Timeout leyendo evento SSE")

    def _post(self, payload: Dict[str, Any]) -> Optional[Any]:
        if not self.endpoint:
            raise MCPConnectionError("SSE sin endpoint")
        try:
            response = self.client.post(
                self.endpoint,
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    **self.config.headers,
                },
            )
        except httpx.HTTPError as exc:
            raise MCPConnectionError(f"No se pudo enviar a SSE: {exc}") from exc
        if response.status_code >= 400:
            raise MCPConnectionError(
                f"HTTP {response.status_code} de '{self.config.name}': "
                f"{response.text[:500]}"
            )
        if response.content and "application/json" in response.headers.get(
            "content-type", ""
        ):
            try:
                return response.json()
            except ValueError:
                return None
        return None

    def request(self, payload: Dict[str, Any], timeout: Optional[float] = None) -> Any:
        with self._lock:
            direct = self._post(payload)
            if isinstance(direct, dict) and direct.get("id") == payload.get("id"):
                if "error" in direct:
                    raise MCPToolCallError(f"MCP error: {direct['error']}")
                return direct.get("result")

            deadline = time.time() + (timeout or self.config.timeout)
            while True:
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise MCPConnectionError(
                        f"Timeout esperando SSE de '{self.config.name}'"
                    )
                event, data = self._next_event(remaining)
                if event not in ("message", ""):
                    continue
                try:
                    message = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if not isinstance(message, dict):
                    continue
                if message.get("id") != payload.get("id"):
                    continue
                if "error" in message:
                    raise MCPToolCallError(f"MCP error: {message['error']}")
                return message.get("result")

    def notify(self, payload: Dict[str, Any]) -> None:
        self._post(payload)

    def close(self) -> None:
        try:
            if self._stream_cm:
                self._stream_cm.__exit__(None, None, None)
        except Exception:
            pass
        self._stream_cm = None
        self._response = None
        self._lines = None
        self.client.close()


# ============================================
# Cliente MCP
# ============================================
class MCPClient:
    """Singleton para gestionar servidores y tools MCP."""

    _instance: Optional["MCPClient"] = None
    _initialized: bool = False

    def __new__(cls) -> "MCPClient":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._servers: Dict[str, MCPServerConfig] = {}
        self._transports: Dict[str, Any] = {}
        self._tools_cache: Dict[str, List[MCPToolSpec]] = {}
        self._connected: Dict[str, bool] = {}
        self._last_errors: Dict[str, str] = {}
        self._persisted_names: set[str] = set()
        self._lock = threading.RLock()
        self._request_id = 0

        self._register_default_servers()
        self._load_persisted_servers()

        MCPClient._initialized = True
        logger.info("MCPClient initialized")

    @classmethod
    def reset_instance(cls) -> None:
        """Solo para tests: descarta el singleton."""
        if cls._instance is not None:
            try:
                cls._instance.stop_all()
            except Exception:
                pass
        cls._instance = None
        cls._initialized = False

    def _register_default_servers(self) -> None:
        defaults: List[MCPServerConfig] = []
        if settings.mcp_filesystem_enabled:
            defaults.append(
                MCPServerConfig(
                    name="filesystem",
                    command="npx",
                    args=[
                        "-y",
                        "@modelcontextprotocol/server-filesystem",
                        settings.mcp_filesystem_path,
                    ],
                )
            )
        if settings.mcp_git_enabled:
            defaults.append(
                MCPServerConfig(
                    name="git",
                    command="npx",
                    args=["-y", "@modelcontextprotocol/server-git", settings.mcp_git_repo_path],
                )
            )
        if settings.mcp_sqlite_enabled:
            defaults.append(
                MCPServerConfig(
                    name="sqlite",
                    command="npx",
                    args=[
                        "-y",
                        "@modelcontextprotocol/server-sqlite",
                        settings.mcp_sqlite_db_path,
                    ],
                )
            )
        if settings.mcp_http_enabled:
            defaults.append(
                MCPServerConfig(
                    name="http",
                    command="npx",
                    args=["-y", "@modelcontextprotocol/server-fetch"],
                )
            )
        if settings.mcp_docker_enabled:
            defaults.append(
                MCPServerConfig(
                    name="docker",
                    command="npx",
                    args=["-y", "@modelcontextprotocol/server-docker"],
                )
            )
        for server in defaults:
            self.register_server(server, persist=False)

    def _load_persisted_servers(self) -> None:
        for raw in load_servers():
            try:
                config = MCPServerConfig.from_dict(raw)
            except Exception as exc:
                logger.error("Servidor MCP persistido inválido: {}", exc)
                continue
            if not config.name:
                continue
            self.register_server(config, persist=False)
            self._persisted_names.add(config.name)

    def _save_persisted(self) -> None:
        servers = [
            self._servers[name].to_dict()
            for name in sorted(self._persisted_names)
            if name in self._servers
        ]
        save_servers(servers)

    def register_server(self, config: MCPServerConfig, persist: bool = False) -> None:
        """Registra o actualiza un servidor."""
        name = config.name.strip()
        if not name:
            raise ValueError("El servidor MCP necesita un nombre")
        config.name = name
        config.transport = config.normalized_transport()

        with self._lock:
            if name in self._connected and self._connected[name]:
                self.stop_server(name)
            self._servers[name] = config
            self._connected.setdefault(name, False)
            self._last_errors.pop(name, None)
            if persist:
                self._persisted_names.add(name)
                self._save_persisted()
        logger.debug("Registered MCP server: {} ({})", name, config.transport)

    def unregister_server(self, name: str) -> bool:
        if name not in self._servers:
            return False
        self.stop_server(name)
        with self._lock:
            del self._servers[name]
            self._connected.pop(name, None)
            self._tools_cache.pop(name, None)
            self._last_errors.pop(name, None)
            if name in self._persisted_names:
                self._persisted_names.discard(name)
                delete_persisted_server(name)
        return True

    def get_server_config(self, name: str) -> Optional[MCPServerConfig]:
        return self._servers.get(name)

    def list_servers(self) -> List[MCPServerConfig]:
        return sorted(self._servers.values(), key=lambda item: item.name.lower())

    def is_connected(self, name: str) -> bool:
        return bool(self._connected.get(name, False))

    def last_error(self, name: str) -> Optional[str]:
        return self._last_errors.get(name)

    def is_persisted(self, name: str) -> bool:
        return name in self._persisted_names

    def tool_count(self, name: str) -> int:
        return len(self._tools_cache.get(name, []))

    # ============================================
    # Lifecycle
    # ============================================
    def _build_transport(self, config: MCPServerConfig):
        transport = config.normalized_transport()
        if transport == "stdio":
            if not config.command:
                raise MCPConnectionError("El servidor stdio necesita un comando")
            return _StdioTransport(config)
        if transport == "http":
            return _HttpTransport(config)
        if transport == "sse":
            return _SseTransport(config)
        raise MCPConnectionError(f"Transporte no soportado: {transport}")

    def _next_request_id(self) -> int:
        with self._lock:
            self._request_id += 1
            return self._request_id

    def _initialize(self, config: MCPServerConfig, transport: Any) -> None:
        request = {
            "jsonrpc": "2.0",
            "id": self._next_request_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "sistema-agentes", "version": "0.1.0"},
            },
        }
        transport.request(request, timeout=config.timeout)
        try:
            transport.notify(
                {"jsonrpc": "2.0", "method": "notifications/initialized"}
            )
        except Exception as exc:
            logger.debug("MCP initialized notification failed: {}", exc)

    def _discover_with_transport(
        self, config: MCPServerConfig, transport: Any
    ) -> List[MCPToolSpec]:
        request = {
            "jsonrpc": "2.0",
            "id": self._next_request_id(),
            "method": "tools/list",
            "params": {},
        }
        result = transport.request(request, timeout=config.timeout)
        if not isinstance(result, dict):
            raise MCPToolDiscoveryError("Respuesta tools/list inválida")
        tools: List[MCPToolSpec] = []
        for item in result.get("tools", []):
            if not isinstance(item, dict) or not item.get("name"):
                continue
            tools.append(
                MCPToolSpec(
                    name=str(item["name"]),
                    description=str(item.get("description", "")),
                    input_schema=item.get("inputSchema") or item.get("input_schema") or {},
                    server_name=config.name,
                    server_command=config.command or config.url or "",
                )
            )
        return tools

    def start_server(self, name: str) -> bool:
        """Inicia un servidor, hace el handshake y descubre tools."""
        config = self._servers.get(name)
        if not config:
            raise MCPConnectionError(f"Servidor no registrado: {name}")
        if not config.enabled:
            logger.warning("Server {} disabled, not starting", name)
            return False
        if self._connected.get(name) and name in self._transports:
            return True

        transport = None
        try:
            transport = self._build_transport(config)
            self._initialize(config, transport)
            tools = self._discover_with_transport(config, transport)
            with self._lock:
                self._transports[name] = transport
                self._tools_cache[name] = tools
                self._connected[name] = True
                self._last_errors.pop(name, None)
            message_bus.publish_sync(
                Topics.MCP_CONNECTED, {"server": name, "tools": len(tools)}
            )
            message_bus.publish_sync(
                Topics.MCP_TOOLS_DISCOVERED,
                {"server": name, "tools": [tool.name for tool in tools]},
            )
            logger.info("MCP server '{}' connected with {} tools", name, len(tools))
            return True
        except Exception as exc:
            if transport is not None:
                try:
                    transport.close()
                except Exception:
                    pass
            with self._lock:
                self._connected[name] = False
                self._last_errors[name] = str(exc)
                self._transports.pop(name, None)
            logger.error("Failed to start MCP server {}: {}", name, exc)
            raise MCPConnectionError(f"Error iniciando servidor {name}: {exc}") from exc

    def stop_server(self, name: str) -> bool:
        with self._lock:
            transport = self._transports.pop(name, None)
            self._connected[name] = False
            self._tools_cache.pop(name, None)
        if transport is not None:
            try:
                transport.close()
            except Exception as exc:
                logger.debug("Error cerrando MCP {}: {}", name, exc)
        message_bus.publish_sync(Topics.MCP_DISCONNECTED, {"server": name})
        logger.info("Stopped MCP server: {}", name)
        return True

    def stop_all(self) -> None:
        for name in list(self._transports.keys()):
            self.stop_server(name)

    # ============================================
    # Discovery & calling
    # ============================================
    def discover_tools(
        self, server_name: str, force: bool = False, start_missing: bool = False
    ) -> List[MCPToolSpec]:
        config = self._servers.get(server_name)
        if not config:
            return []
        if not self._connected.get(server_name):
            if not start_missing:
                return self._tools_cache.get(server_name, [])
            self.start_server(server_name)
        elif force:
            transport = self._transports.get(server_name)
            if transport is not None:
                tools = self._discover_with_transport(config, transport)
                with self._lock:
                    self._tools_cache[server_name] = tools
        return self._tools_cache.get(server_name, [])

    def get_all_tools(self) -> Dict[str, List[MCPToolSpec]]:
        return dict(self._tools_cache)

    def call_tool(
        self, server_name: str, tool_name: str, arguments: Dict[str, Any]
    ) -> Any:
        if not self._connected.get(server_name):
            self.start_server(server_name)
        transport = self._transports.get(server_name)
        if transport is None:
            raise MCPToolCallError(f"Servidor {server_name} no está corriendo")

        request = {
            "jsonrpc": "2.0",
            "id": self._next_request_id(),
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        try:
            result = transport.request(
                request, timeout=self._servers[server_name].timeout
            )
            message_bus.publish_sync(
                Topics.MCP_TOOL_CALLED,
                {"server": server_name, "tool": tool_name, "status": "success"},
            )
            return result
        except Exception as exc:
            message_bus.publish_sync(
                Topics.MCP_TOOL_CALLED,
                {"server": server_name, "tool": tool_name, "status": "error"},
            )
            raise MCPToolCallError(
                f"Error llamando '{tool_name}' en '{server_name}': {exc}"
            ) from exc

    async def call_tool_async(
        self, server_name: str, tool_name: str, arguments: Dict[str, Any]
    ) -> Any:
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, self.call_tool, server_name, tool_name, arguments
        )


# ============================================
# Helpers
# ============================================
mcp_client = MCPClient()


def get_runtime_info() -> Dict[str, Any]:
    """Estado del runtime local para servidores MCP stdio."""
    node = shutil.which("node")
    npx = shutil.which("npx")
    version: Optional[str] = None
    if node:
        try:
            out = subprocess.run(
                [node, "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            version = (out.stdout or out.stderr or "").strip() or None
        except Exception:
            version = None
    return {
        "node": node,
        "node_version": version,
        "npx": npx,
        "ready": bool(node and npx),
        "platform": os.name,
        "servers_path": str(servers_path()),
    }


def check_mcp_servers(start_missing: bool = False) -> Dict[str, bool]:
    """Verifica el estado; opcionalmente intenta arrancar los desconectados."""
    results: Dict[str, bool] = {}
    for name, config in mcp_client._servers.items():
        if not config.enabled:
            results[name] = False
            continue
        if mcp_client.is_connected(name):
            results[name] = True
            continue
        if start_missing:
            try:
                results[name] = mcp_client.start_server(name)
            except Exception:
                results[name] = False
        else:
            results[name] = False
    return results


def discover_all_mcp_tools(
    start_missing: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """Descubre tools de todos los servidores habilitados."""
    results: Dict[str, List[Dict[str, Any]]] = {}
    for name, config in mcp_client._servers.items():
        if not config.enabled:
            continue
        try:
            tools = mcp_client.discover_tools(name, start_missing=start_missing)
        except Exception:
            tools = []
        results[name] = [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
            }
            for tool in tools
        ]
    return results


def get_mcp_tool_spec(server_name: str, tool_name: str) -> Optional[MCPToolSpec]:
    for tool in mcp_client._tools_cache.get(server_name, []):
        if tool.name == tool_name:
            return tool
    return None
