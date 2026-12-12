"""MCP Tools Wrapper - Crea tools @tool dinámicamente desde specs MCP descubiertos.

Principios:
- Factory Pattern: Genera tools CrewAI compatibles en runtime
- Interface Segregation: Cada tool MCP expuesta como tool individual
- Open/Closed: Nuevos servers MCP -> tools automáticas sin código extra
"""
import json
from typing import Dict, List, Optional, Any, Callable
from crewai.tools import BaseTool, tool
from pydantic import Field
from loguru import logger

from src.tools.mcp_client import mcp_client, MCPToolSpec, get_mcp_tool_spec
from src.core.exceptions import ToolExecutionError, ToolValidationError


# ============================================
# Dynamic Tool Creation
# ============================================
def _create_mcp_tool_function(spec: MCPToolSpec) -> Callable:
    """Crea función tool dinámicamente desde spec MCP."""

    # Generar signature y docstring desde input_schema
    properties = spec.input_schema.get("properties", {})
    required = set(spec.input_schema.get("required", []))

    # Construir parámetros para la función
    param_docs = []
    for prop_name, prop_schema in properties.items():
        prop_type = prop_schema.get("type", "string")
        prop_desc = prop_schema.get("description", "")
        is_required = prop_name in required
        param_docs.append(f"        {prop_name} ({prop_type}): {prop_desc}{' [REQUIRED]' if is_required else ''}")

    param_list = ", ".join(properties.keys()) if properties else ""

    # Docstring dinámico
    docstring = f"""{spec.description}

    Args:
{chr(10).join(param_docs)}

    Returns:
        Resultado de la tool MCP como string
    """

    def mcp_tool_func(**kwargs) -> str:
        """Función tool generada dinámicamente."""
        try:
            # Validar argumentos requeridos
            for req in required:
                if req not in kwargs:
                    raise ToolValidationError(f"Parámetro requerido faltante: {req}")

            # Llamar a servidor MCP
            result = mcp_client.call_tool(spec.server_name, spec.name, kwargs)

            # Serializar resultado
            if isinstance(result, (dict, list)):
                return json.dumps(result, indent=2, ensure_ascii=False)
            return str(result)

        except ToolValidationError:
            raise
        except Exception as e:
            logger.error(f"Error en MCP tool {spec.server_name}.{spec.name}: {e}")
            raise ToolExecutionError(f"Error ejecutando tool MCP: {e}")

    # Establecer metadata
    mcp_tool_func.__name__ = f"mcp_{spec.server_name}_{spec.name}"
    mcp_tool_func.__doc__ = docstring
    mcp_tool_func.__annotations__ = {k: str for k in properties.keys()}
    mcp_tool_func.__annotations__["return"] = str

    return mcp_tool_func


def create_mcp_tool(spec: MCPToolSpec) -> BaseTool:
    """Crea una instancia BaseTool de CrewAI desde spec MCP."""
    func = _create_mcp_tool_function(spec)

    # Usar decorator @tool de CrewAI
    crewai_tool = tool(spec.name)(func)

    # Agregar metadata MCP
    crewai_tool.mcp_server = spec.server_name
    crewai_tool.mcp_tool_name = spec.name
    crewai_tool.input_schema = spec.input_schema

    return crewai_tool


def create_mcp_tools_for_server(server_name: str) -> List[BaseTool]:
    """Crea todas las tools para un servidor MCP específico."""
    specs = mcp_client._tools_cache.get(server_name, [])
    if not specs:
        # Intentar descubrir (y arrancar si es necesario)
        specs = mcp_client.discover_tools(server_name, start_missing=True)

    tools = []
    for spec in specs:
        try:
            tool_instance = create_mcp_tool(spec)
            tools.append(tool_instance)
            logger.debug(f"Created MCP tool: {server_name}.{spec.name}")
        except Exception as e:
            logger.error(f"Failed to create MCP tool {server_name}.{spec.name}: {e}")

    return tools


def create_all_mcp_tools() -> List[BaseTool]:
    """Crea tools para TODOS los servidores MCP conectados."""
    all_tools = []
    for server_name in mcp_client._tools_cache.keys():
        all_tools.extend(create_mcp_tools_for_server(server_name))
    return all_tools


# ============================================
# Tool Discovery & Registry
# ============================================
def discover_mcp_tools(
    server_name: Optional[str] = None,
    start_missing: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """Descubre y retorna metadata de tools MCP disponibles.

    Args:
        server_name: Servidor específico (None = todos)
        start_missing: Arrancar servidores detenidos (solo para acciones explícitas)

    Returns:
        Dict {server_name: [tool_metadata]}
    """
    results = {}

    servers = [server_name] if server_name else list(mcp_client._servers.keys())

    for name in servers:
        config = mcp_client._servers.get(name)
        if not config or not config.enabled:
            continue

        # Solo arranca si se pidió explícitamente; listar no debe tener efectos.
        if name not in mcp_client._tools_cache:
            try:
                mcp_client.discover_tools(name, start_missing=start_missing)
            except Exception as exc:
                logger.debug("No se pudieron descubrir tools de {}: {}", name, exc)

        specs = mcp_client._tools_cache.get(name, [])
        results[name] = [
            {
                "name": s.name,
                "description": s.description,
                "input_schema": s.input_schema,
                "crewai_tool_name": f"mcp_{name}_{s.name}",
            }
            for s in specs
        ]

    return results


def get_mcp_tool_by_name(server_name: str, tool_name: str) -> Optional[BaseTool]:
    """Obtiene una tool MCP específica por nombre (la crea si no existe)."""
    spec = get_mcp_tool_spec(server_name, tool_name)
    if not spec:
        return None
    return create_mcp_tool(spec)


# ============================================
# Auto-registration Helpers (para integración con Agent Factory)
# ==========================================__
def get_mcp_tools_for_agent(agent_role: str) -> List[BaseTool]:
    """Retorna tools MCP recomendadas para un rol de agente.

    Mapeo basado en capacidades típicas por rol.
    """
    role_to_mcp = {
        "Investigador Técnico Senior": ["filesystem", "http", "git"],
        "Arquitecto de Documentación Técnica": ["filesystem", "git"],
        "Senior Code Reviewer & Architect": ["filesystem", "git", "sqlite"],
        "Technical Project Planner": ["filesystem", "git"],
        "Software Architect": ["filesystem", "git", "sqlite"],
        "QA Engineer & Test Architect": ["filesystem", "shell", "sqlite"],
    }

    recommended_servers = role_to_mcp.get(agent_role, ["filesystem"])
    tools = []

    for server in recommended_servers:
        if server in mcp_client._servers and mcp_client._servers[server].enabled:
            tools.extend(create_mcp_tools_for_server(server))

    return tools


def list_all_mcp_tools_flat(
    start_missing: bool = False,
) -> List[Dict[str, Any]]:
    """Lista plana de todas las tools MCP disponibles (para UI)."""
    flat = []
    for server_name, tools in discover_mcp_tools(start_missing=start_missing).items():
        for tool_meta in tools:
            flat.append({
                **tool_meta,
                "server": server_name,
                "full_name": f"{server_name}.{tool_meta['name']}",
                "category": "mcp",
            })
    return flat