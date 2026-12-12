"""Agents package - Factory Pattern para creación de agentes."""
from src.agents.base import BaseAgent, AgentConfig
from src.agents.fabrica_agentes import (
    crear_investigador,
    crear_redactor,
    crear_revisor_codigo,
    AGENT_FACTORIES,
    get_agent_factory,
)
from src.agents.registry import AgentRegistry, agent_registry

__all__ = [
    "BaseAgent",
    "AgentConfig",
    "crear_investigador",
    "crear_redactor",
    "crear_revisor_codigo",
    "AGENT_FACTORIES",
    "get_agent_factory",
    "AgentRegistry",
    "agent_registry",
]