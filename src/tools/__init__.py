"""Tools package - Herramientas locales y MCP para agentes."""
from src.tools.herramientas import (
    get_available_tools,
    list_available_tools,
    TOOL_REGISTRY,
)
from src.tools.mcp_client import MCPClient, mcp_client, check_mcp_servers
from src.tools.mcp_tools import (
    create_mcp_tool,
    create_mcp_tools_for_server,
    create_all_mcp_tools,
    discover_mcp_tools,
    get_mcp_tool_by_name,
    get_mcp_tools_for_agent,
    list_all_mcp_tools_flat,
)

__all__ = [
    "get_available_tools",
    "list_available_tools",
    "TOOL_REGISTRY",
    "MCPClient",
    "mcp_client",
    "check_mcp_servers",
    "create_mcp_tool",
    "create_mcp_tools_for_server",
    "create_all_mcp_tools",
    "discover_mcp_tools",
    "get_mcp_tool_by_name",
    "get_mcp_tools_for_agent",
    "list_all_mcp_tools_flat",
]