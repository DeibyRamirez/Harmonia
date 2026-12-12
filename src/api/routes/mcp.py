"""API Routes - MCP servers, tools y runtime local."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.tools.mcp_client import (
    MCP_PROTOCOL_VERSION,
    MCPServerConfig,
    check_mcp_servers,
    get_runtime_info,
    mask_mapping,
    mcp_client,
    merge_masked_mapping,
    normalize_transport,
)
from src.tools.mcp_store import servers_path
from src.tools.mcp_tools import (
    create_mcp_tools_for_server,
    discover_mcp_tools,
    get_mcp_tool_by_name,
    list_all_mcp_tools_flat,
)

router = APIRouter(prefix="/mcp", tags=["mcp"])

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class MCPServerConfigRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    command: str = ""
    args: List[str] = Field(default_factory=list)
    env: Dict[str, str] = Field(default_factory=dict)
    headers: Dict[str, str] = Field(default_factory=dict)
    transport: str = "stdio"
    url: Optional[str] = None
    enabled: bool = True
    auto_start: bool = True
    timeout: int = Field(30, ge=5, le=300)


class MCPServerResponse(BaseModel):
    name: str
    command: str
    args: List[str]
    env: Dict[str, str]
    headers: Dict[str, str]
    transport: str
    url: Optional[str]
    enabled: bool
    auto_start: bool
    timeout: int
    connected: bool
    tools_count: int
    last_error: Optional[str] = None


class MCPToolCallRequest(BaseModel):
    server: str
    tool: str
    arguments: Dict[str, Any] = Field(default_factory=dict)


class MCPToolResponse(BaseModel):
    server: str
    tool: str
    result: Any


def _server_response(config: MCPServerConfig) -> MCPServerResponse:
    return MCPServerResponse(
        name=config.name,
        command=config.command,
        args=config.args,
        env=mask_mapping(config.env),
        headers=mask_mapping(config.headers),
        transport=config.normalized_transport(),
        url=config.url,
        enabled=config.enabled,
        auto_start=config.auto_start,
        timeout=config.timeout,
        connected=mcp_client.is_connected(config.name),
        tools_count=mcp_client.tool_count(config.name),
        last_error=mcp_client.last_error(config.name),
    )


def _validate_name(name: str) -> str:
    value = name.strip()
    if not _NAME_RE.match(value):
        raise HTTPException(
            400,
            "Nombre inválido: usa letras, números, guiones, puntos o guion bajo "
            "(máx. 64, sin espacios)",
        )
    return value


def _build_config(
    request: MCPServerConfigRequest,
    name: str,
    existing: Optional[MCPServerConfig] = None,
) -> MCPServerConfig:
    name = _validate_name(name)
    transport = normalize_transport(request.transport)
    command = request.command.strip()
    url = (request.url or "").strip() or None

    if transport == "stdio" and not command:
        raise HTTPException(400, "El transporte stdio necesita un comando (ej. npx)")
    if transport in ("http", "sse") and not url:
        raise HTTPException(400, "El transporte HTTP/SSE necesita una URL")

    env = dict(request.env)
    headers = dict(request.headers)
    if existing:
        env = merge_masked_mapping(env, existing.env)
        headers = merge_masked_mapping(headers, existing.headers)
    else:
        env = {key: value for key, value in env.items() if value != "••••••••"}
        headers = {
            key: value for key, value in headers.items() if value != "••••••••"
        }

    return MCPServerConfig(
        name=name,
        command=command,
        args=[str(arg) for arg in request.args],
        env=env,
        headers=headers,
        transport=transport,
        url=url,
        enabled=request.enabled,
        auto_start=request.auto_start,
        timeout=request.timeout,
    )


# ============================================
# Runtime
# ============================================
@router.get("/runtime")
def runtime_info():
    """Comprueba Node/npx y la ruta de persistencia."""
    info = get_runtime_info()
    info["protocol_version"] = MCP_PROTOCOL_VERSION
    info["servers_path"] = str(servers_path())
    return info


# ============================================
# Servers
# ============================================
@router.get("/servers", response_model=List[MCPServerResponse])
def list_servers():
    """Lista los servidores MCP registrados (secretos enmascarados)."""
    return [_server_response(config) for config in mcp_client.list_servers()]


@router.get("/servers/{server_name}", response_model=MCPServerResponse)
def get_server(server_name: str):
    config = mcp_client.get_server_config(server_name)
    if not config:
        raise HTTPException(404, f"Servidor '{server_name}' no encontrado")
    return _server_response(config)


@router.post("/servers", response_model=MCPServerResponse)
def register_server(config: MCPServerConfigRequest, start: bool = False):
    """Registra/actualiza un servidor y lo persiste en data/mcp_servers.json."""
    existing = mcp_client.get_server_config(config.name.strip())
    server_config = _build_config(config, config.name, existing)
    mcp_client.register_server(server_config, persist=True)

    if start and server_config.enabled:
        try:
            mcp_client.start_server(server_config.name)
        except Exception as exc:
            raise HTTPException(
                500,
                f"Servidor guardado, pero no se pudo iniciar: {exc}",
            ) from exc
    return _server_response(server_config)


@router.put("/servers/{server_name}", response_model=MCPServerResponse)
def update_server(server_name: str, config: MCPServerConfigRequest):
    """Actualiza un servidor existente."""
    existing = mcp_client.get_server_config(server_name)
    if not existing:
        raise HTTPException(404, f"Servidor '{server_name}' no encontrado")
    server_config = _build_config(config, server_name, existing)
    mcp_client.register_server(server_config, persist=True)
    return _server_response(server_config)


@router.delete("/servers/{server_name}")
def unregister_server(server_name: str):
    if mcp_client.unregister_server(server_name):
        return {"message": f"Servidor '{server_name}' desregistrado"}
    raise HTTPException(404, f"Servidor '{server_name}' no encontrado")


@router.post("/servers/{server_name}/start")
def start_server(server_name: str):
    config = mcp_client.get_server_config(server_name)
    if not config:
        raise HTTPException(404, f"Servidor '{server_name}' no encontrado")
    try:
        connected = mcp_client.start_server(server_name)
        return {
            "message": (
                f"Servidor '{server_name}' iniciado"
                if connected
                else f"Servidor '{server_name}' deshabilitado"
            ),
            "connected": connected,
            "tools_count": mcp_client.tool_count(server_name),
        }
    except Exception as exc:
        raise HTTPException(500, f"Error iniciando servidor: {exc}") from exc


@router.post("/servers/{server_name}/stop")
def stop_server(server_name: str):
    if not mcp_client.get_server_config(server_name):
        raise HTTPException(404, f"Servidor '{server_name}' no encontrado")
    mcp_client.stop_server(server_name)
    return {"message": f"Servidor '{server_name}' detenido", "connected": False}


@router.post("/servers/{server_name}/restart")
def restart_server(server_name: str):
    if not mcp_client.get_server_config(server_name):
        raise HTTPException(404, f"Servidor '{server_name}' no encontrado")
    mcp_client.stop_server(server_name)
    try:
        connected = mcp_client.start_server(server_name)
    except Exception as exc:
        raise HTTPException(500, f"Error reiniciando servidor: {exc}") from exc
    return {
        "message": f"Servidor '{server_name}' reiniciado",
        "connected": connected,
        "tools_count": mcp_client.tool_count(server_name),
    }


@router.get("/health")
def check_servers_health():
    """Estado actual; no arranca servidores como efecto secundario."""
    return check_mcp_servers(start_missing=False)


# ============================================
# Tools
# ============================================
@router.get("/tools")
def list_all_tools(server: Optional[str] = None, start: bool = False):
    """Lista tools descubiertas; `start=true` arranca el servidor indicado."""
    return discover_mcp_tools(server, start_missing=start)


@router.get("/tools/flat")
def list_all_tools_flat(start: bool = False):
    return list_all_mcp_tools_flat(start_missing=start)


@router.get("/tools/{server_name}/{tool_name}")
def get_tool_spec(server_name: str, tool_name: str):
    from src.tools.mcp_client import get_mcp_tool_spec

    spec = get_mcp_tool_spec(server_name, tool_name)
    if not spec:
        raise HTTPException(
            404, f"Tool '{tool_name}' en servidor '{server_name}' no encontrada"
        )
    return {
        "name": spec.name,
        "description": spec.description,
        "input_schema": spec.input_schema,
        "server_name": spec.server_name,
        "server_command": spec.server_command,
    }


@router.post("/tools/call", response_model=MCPToolResponse)
def call_mcp_tool(request: MCPToolCallRequest):
    try:
        result = mcp_client.call_tool(
            request.server, request.tool, request.arguments
        )
        return MCPToolResponse(
            server=request.server,
            tool=request.tool,
            result=result,
        )
    except Exception as exc:
        raise HTTPException(500, f"Error llamando tool: {exc}") from exc


@router.post("/discover")
def discover_tools(server: Optional[str] = None, force: bool = False):
    """Fuerza el descubrimiento de tools en uno o todos los servidores."""
    names = [server] if server else list(mcp_client._servers.keys())
    results: Dict[str, Any] = {}
    for name in names:
        config = mcp_client.get_server_config(name)
        if not config or not config.enabled:
            continue
        try:
            tools = mcp_client.discover_tools(
                name, force=force, start_missing=True
            )
        except Exception as exc:
            results[name] = {"tools_found": 0, "error": str(exc), "tools": []}
            continue
        results[name] = {
            "tools_found": len(tools),
            "tools": [tool.name for tool in tools],
        }
    if server:
        return {"server": server, **results.get(server, {"tools_found": 0, "tools": []})}
    return results


@router.get("/tools/crewai/{server_name}")
def get_crewai_tools(server_name: str):
    tools = create_mcp_tools_for_server(server_name)
    return {
        "server": server_name,
        "tools": [
            {
                "name": tool.name,
                "description": tool.description,
                "mcp_server": getattr(tool, "mcp_server", None),
                "mcp_tool_name": getattr(tool, "mcp_tool_name", None),
            }
            for tool in tools
        ],
    }


@router.get("/tools/{server_name}/{tool_name}/test")
def tool_test_help(server_name: str, tool_name: str):
    """Devuelve la spec para probar una tool desde la UI."""
    tool = get_mcp_tool_by_name(server_name, tool_name)
    if not tool:
        raise HTTPException(404, "Tool no encontrada")
    return {"name": tool.name, "description": tool.description}
