"""API package - FastAPI REST API + WebSocket para el sistema multi-agente."""
from src.api.main import create_app
from src.api.routes import crews, agents, tasks, mcp

__all__ = [
    "create_app",
    "crews",
    "agents",
    "tasks",
    "mcp",
]