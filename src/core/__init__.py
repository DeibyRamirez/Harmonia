"""Core package - Funcionalidades transversales del sistema."""
from src.core.exceptions import (
    SistemaAgentesError,
    ConfigurationError,
    ModelError,
    ToolError,
    MCPError,
    PersistenceError,
    AgentError,
    TaskError,
    CrewError,
)
from src.core.message_bus import MessageBus, message_bus, Event
from src.core.persistence import PersistenceLayer, persistence

__all__ = [
    # Exceptions
    "SistemaAgentesError",
    "ConfigurationError",
    "ModelError",
    "ToolError",
    "MCPError",
    "PersistenceError",
    "AgentError",
    "TaskError",
    "CrewError",
    # Message Bus
    "MessageBus",
    "message_bus",
    "Event",
    # Persistence
    "PersistenceLayer",
    "persistence",
]