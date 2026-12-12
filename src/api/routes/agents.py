"""API Routes - Agents management."""
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from src.agents.registry import agent_registry, list_agent_types
from src.agents.fabrica_agentes import AGENT_FACTORIES, get_agent_factory

router = APIRouter(prefix="/agents", tags=["agents"])


# ============================================
# Request/Response Models
# ============================================
class AgentTypeResponse(BaseModel):
    key: str
    name: str
    role: str
    description: str
    tags: List[str]
    default_model: str
    default_tools: List[str]


class AgentCreateRequest(BaseModel):
    agent_type: str = Field(..., description="Tipo de agente (key en registry)")
    instance_id: Optional[str] = Field(None, description="ID personalizado para la instancia")
    model: Optional[str] = Field(None, description="Override modelo: fast, reasoning, code")
    tools: Optional[List[str]] = Field(None, description="Override tools")
    config_overrides: Optional[Dict[str, Any]] = Field(None)


class AgentInstanceResponse(BaseModel):
    instance_id: str
    agent_type: str
    role: str
    model: str
    tools: List[str]
    config: Dict[str, Any]


class AgentListResponse(BaseModel):
    agents: List[AgentInstanceResponse]
    total: int


# ============================================
# Endpoints
# ============================================
@router.get("/types", response_model=Dict[str, AgentTypeResponse])
def list_agent_types_endpoint():
    """Lista todos los tipos de agentes disponibles (templates)."""
    types = list_agent_types()
    return {
        key: AgentTypeResponse(
            key=key,
            name=info["name"],
            role=info["role"],
            description=info["description"],
            tags=info["tags"],
            default_model=info["default_model"],
            default_tools=info["default_tools"],
        )
        for key, info in types.items()
    }


@router.get("/types/{agent_type}")
def get_agent_type(agent_type: str):
    """Obtiene detalle de un tipo de agente."""
    types = list_agent_types()
    if agent_type not in types:
        raise HTTPException(404, f"Tipo de agente '{agent_type}' no encontrado")
    return AgentTypeResponse(key=agent_type, **types[agent_type])


@router.post("/instances", response_model=AgentInstanceResponse)
def create_agent_instance(request: AgentCreateRequest):
    """Crea una instancia de agente."""
    try:
        factory = get_agent_factory(request.agent_type)

        # Preparar kwargs
        kwargs = {}
        if request.model:
            kwargs["modelo"] = request.model
        if request.tools:
            kwargs["herramientas"] = request.tools  # Nota: nombres, no instancias
        if request.config_overrides:
            kwargs.update(request.config_overrides)

        # Crear instancia
        instance_id = request.instance_id or f"{request.agent_type}_{len(agent_registry._instances)}"
        agent = agent_registry.create_agent(request.agent_type, instance_id, **kwargs)

        return AgentInstanceResponse(
            instance_id=instance_id,
            agent_type=request.agent_type,
            role=agent.role,
            model=kwargs.get("modelo", "reasoning"),
            tools=[t.name for t in agent.tools],
            config=kwargs,
        )

    except Exception as e:
        raise HTTPException(400, f"Error creando agente: {str(e)}")


@router.get("/instances", response_model=AgentListResponse)
def list_agent_instances():
    """Lista todas las instancias de agentes creadas."""
    instances = agent_registry.list_instances()
    return AgentListResponse(
        agents=[
            AgentInstanceResponse(
                instance_id=i["instance_id"],
                agent_type=i["factory_key"],
                role=i["agent_role"],
                model=i["params"].get("modelo", "unknown"),
                tools=i["params"].get("herramientas", []),
                config=i["params"],
            )
            for i in instances
        ],
        total=len(instances),
    )


@router.get("/instances/{instance_id}")
def get_agent_instance(instance_id: str):
    """Obtiene una instancia específica."""
    agent = agent_registry.get_agent(instance_id)
    if not agent:
        raise HTTPException(404, f"Instancia '{instance_id}' no encontrada")

    # Buscar config
    config = agent_registry._instance_configs.get(instance_id, {})

    return AgentInstanceResponse(
        instance_id=instance_id,
        agent_type=config.get("factory_key", "unknown"),
        role=agent.role,
        model=config.get("params", {}).get("modelo", "unknown"),
        tools=[t.name for t in agent.tools],
        config=config.get("params", {}),
    )


@router.delete("/instances/{instance_id}")
def delete_agent_instance(instance_id: str):
    """Elimina una instancia del cache."""
    if agent_registry.remove_agent(instance_id):
        return {"message": f"Instancia '{instance_id}' eliminada"}
    raise HTTPException(404, f"Instancia '{instance_id}' no encontrada")


@router.post("/instances/{instance_id}/tools")
def add_tool_to_agent(instance_id: str, tool_name: str):
    """Añade tool a una instancia de agente (requiere recreación)."""
    agent = agent_registry.get_agent(instance_id)
    if not agent:
        raise HTTPException(404, f"Instancia '{instance_id}' no encontrada")

    # Para añadir tool, necesitamos recrear el agente
    config = agent_registry._instance_configs.get(instance_id, {})
    factory_key = config.get("factory_key")
    params = config.get("params", {})

    # Obtener tools actuales + nueva
    current_tools = params.get("herramientas", [])
    if tool_name not in current_tools:
        current_tools.append(tool_name)
        params["herramientas"] = current_tools

    # Recrear
    agent_registry.remove_agent(instance_id)
    new_agent = agent_registry.create_agent(factory_key, instance_id, **params)

    return {"message": f"Tool '{tool_name}' añadida", "tools": [t.name for t in new_agent.tools]}


@router.get("/registry/stats")
def get_registry_stats():
    """Estadísticas del registry."""
    return agent_registry.get_stats()