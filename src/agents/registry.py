"""Agent Registry - Singleton para registro y descubrimiento dinámico de agentes.

Principios:
- Singleton: Un solo registry global para todo el sistema
- Open/Closed: Registrar nuevos tipos sin modificar código existente
- Interface Segregation: Métodos específicos: register, get, list, discover
"""
from typing import Dict, List, Optional, Callable, Any, Set
from dataclasses import dataclass, field
from crewai import Agent
from crewai.tools import BaseTool
from loguru import logger

from src.agents.fabrica_agentes import AGENT_FACTORIES, list_agent_types
from src.core.exceptions import AgentNotFoundError, AgentCreationError


@dataclass
class AgentRegistration:
    """Registro de un agente instanciado o factory."""
    key: str
    name: str
    role: str
    description: str
    factory: Callable[..., Agent]
    default_tools: List[str] = field(default_factory=list)
    tags: Set[str] = field(default_factory=set)
    is_active: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)


class AgentRegistry:
    """Registry centralizado de agentes - Singleton.

    Funciones:
    - Registro de factories (tipos de agentes disponibles)
    - Instanciación y cacheo de agentes concretos
    - Descubrimiento por tags, roles, capacidades
    - Lifecycle management (activar/desactivar)
    """

    _instance: Optional["AgentRegistry"] = None
    _initialized: bool = False

    def __new__(cls) -> "AgentRegistry":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self._factories: Dict[str, AgentRegistration] = {}
        self._instances: Dict[str, Agent] = {}  # Cache de instancias creadas
        self._instance_configs: Dict[str, Dict] = {}  # Config usada para cada instancia

        # Auto-registrar factories built-in
        self._register_builtin_factories()

        AgentRegistry._initialized = True
        logger.info(f"AgentRegistry initialized with {len(self._factories)} built-in agents")

    def _register_builtin_factories(self) -> None:
        """Registra todos los factories built-in al iniciar."""
        agent_info = list_agent_types()
        for key, factory in AGENT_FACTORIES.items():
            info = agent_info.get(key, {})
            self.register_factory(
                key=key,
                name=info.get("name", key),
                role=info.get("role", key),
                description=info.get("description", ""),
                factory=factory,
                default_tools=info.get("default_tools", []),
                tags=info.get("tags", set()),
            )

    # ============================================
    # Factory Registration
    # ============================================
    def register_factory(
        self,
        key: str,
        name: str,
        role: str,
        description: str,
        factory: Callable[..., Agent],
        default_tools: Optional[List[str]] = None,
        tags: Optional[Set[str]] = None,
        metadata: Optional[Dict] = None,
    ) -> AgentRegistration:
        """Registra un factory de agente (tipo de agente)."""
        if key in self._factories:
            logger.warning(f"Overwriting factory for agent key: {key}")

        registration = AgentRegistration(
            key=key,
            name=name,
            role=role,
            description=description,
            factory=factory,
            default_tools=default_tools or [],
            tags=tags or set(),
            metadata=metadata or {},
        )
        self._factories[key] = registration
        logger.debug(f"Registered agent factory: {key} ({name})")
        return registration

    def unregister_factory(self, key: str) -> bool:
        """Elimina un factory del registry."""
        if key in self._factories:
            del self._factories[key]
            # Limpiar instancias cacheadas de este tipo
            self._instances = {k: v for k, v in self._instances.items() if not k.startswith(f"{key}_")}
            logger.info(f"Unregistered agent factory: {key}")
            return True
        return False

    def get_factory(self, key: str) -> AgentRegistration:
        """Obtiene registro de factory por key."""
        if key not in self._factories:
            raise AgentNotFoundError(f"Factory no registrado: {key}")
        return self._factories[key]

    def list_factories(self, active_only: bool = True) -> List[AgentRegistration]:
        """Lista todos los factories registrados."""
        factories = list(self._factories.values())
        if active_only:
            factories = [f for f in factories if f.is_active]
        return factories

    # ============================================
    # Agent Instantiation & Caching
    # ============================================
    def create_agent(
        self,
        key: str,
        instance_id: Optional[str] = None,
        **kwargs,
    ) -> Agent:
        """Crea una instancia de agente usando su factory.

        Args:
            key: Key del factory registrado
            instance_id: ID único para esta instancia (auto-generado si None)
            **kwargs: Parámetros para el factory (herramientas, modelo, overrides)

        Returns:
            Instancia crewai.Agent
        """
        factory_reg = self.get_factory(key)

        # Generar instance_id si no proporcionado
        if instance_id is None:
            instance_id = f"{key}_{len([k for k in self._instances if k.startswith(key)])}"

        # Crear agente via factory
        agent = factory_reg.factory(**kwargs)

        # Cachear
        self._instances[instance_id] = agent
        self._instance_configs[instance_id] = {
            "factory_key": key,
            "params": kwargs,
            "created_at": logger._core.now().timestamp() if hasattr(logger._core, 'now') else None,
        }

        logger.debug(f"Created agent instance: {instance_id} (factory: {key})")
        return agent

    def get_agent(self, instance_id: str) -> Optional[Agent]:
        """Obtiene instancia cacheada por ID."""
        return self._instances.get(instance_id)

    def get_or_create_agent(
        self,
        key: str,
        instance_id: Optional[str] = None,
        **kwargs,
    ) -> Agent:
        """Obtiene instancia cacheada o crea nueva si no existe."""
        if instance_id and instance_id in self._instances:
            return self._instances[instance_id]
        return self.create_agent(key, instance_id, **kwargs)

    def remove_agent(self, instance_id: str) -> bool:
        """Elimina instancia del cache."""
        if instance_id in self._instances:
            del self._instances[instance_id]
            self._instance_configs.pop(instance_id, None)
            logger.debug(f"Removed agent instance: {instance_id}")
            return True
        return False

    def clear_instances(self, factory_key: Optional[str] = None) -> int:
        """Limpia instancias cacheadas. Si factory_key, solo de ese tipo."""
        if factory_key:
            to_remove = [k for k in self._instances if k.startswith(f"{factory_key}_")]
            for k in to_remove:
                del self._instances[k]
                self._instance_configs.pop(k, None)
            return len(to_remove)
        else:
            count = len(self._instances)
            self._instances.clear()
            self._instance_configs.clear()
            return count

    def list_instances(self) -> List[Dict[str, Any]]:
        """Lista todas las instancias cacheadas con metadata."""
        return [
            {
                "instance_id": inst_id,
                "factory_key": config["factory_key"],
                "params": config["params"],
                "agent_role": agent.role if hasattr(agent, 'role') else "unknown",
            }
            for inst_id, (agent, config) in
            zip(self._instances.keys(), zip(self._instances.values(), self._instance_configs.values()))
        ]

    # ============================================
    # Discovery & Query
    # ============================================
    def find_by_tag(self, tag: str, active_only: bool = True) -> List[AgentRegistration]:
        """Busca factories por tag."""
        factories = self.list_factories(active_only)
        return [f for f in factories if tag in f.tags]

    def find_by_role(self, role_substring: str, active_only: bool = True) -> List[AgentRegistration]:
        """Busca factories por substring en role (case-insensitive)."""
        factories = self.list_factories(active_only)
        role_lower = role_substring.lower()
        return [f for f in factories if role_lower in f.role.lower()]

    def find_by_capability(self, tool_name: str, active_only: bool = True) -> List[AgentRegistration]:
        """Busca factories que usan una tool por defecto."""
        factories = self.list_factories(active_only)
        return [f for f in factories if tool_name in f.default_tools]

    def get_all_tags(self) -> Set[str]:
        """Retorna todos los tags únicos registrados."""
        tags = set()
        for f in self._factories.values():
            tags.update(f.tags)
        return tags

    # ============================================
    # Activation/Deactivation
    # ============================================
    def activate(self, key: str) -> bool:
        """Activa un factory (disponible para uso)."""
        if key in self._factories:
            self._factories[key].is_active = True
            return True
        return False

    def deactivate(self, key: str) -> bool:
        """Desactiva un factory (no disponible para nuevas instancias)."""
        if key in self._factories:
            self._factories[key].is_active = False
            return True
        return False

    # ============================================
    # Stats & Health
    # ============================================
    def get_stats(self) -> Dict[str, Any]:
        """Estadísticas del registry."""
        return {
            "total_factories": len(self._factories),
            "active_factories": len([f for f in self._factories.values() if f.is_active]),
            "cached_instances": len(self._instances),
            "factories_by_tag": {
                tag: len(self.find_by_tag(tag))
                for tag in self.get_all_tags()
            },
        }


# ============================================
# Instancia global singleton
# ============================================
agent_registry = AgentRegistry()


# ============================================
# Helpers de conveniencia
# ============================================
def register_agent_factory(
    key: str,
    factory: Callable[..., Agent],
    name: str,
    role: str,
    description: str = "",
    default_tools: Optional[List[str]] = None,
    tags: Optional[Set[str]] = None,
) -> AgentRegistration:
    """Helper para registrar factory desde fuera (plugins, UI, config)."""
    return agent_registry.register_factory(
        key=key,
        name=name,
        role=role,
        description=description,
        factory=factory,
        default_tools=default_tools,
        tags=tags,
    )


def create_agent(key: str, **kwargs) -> Agent:
    """Helper directo: from src.agents.registry import create_agent"""
    return agent_registry.create_agent(key, **kwargs)


def get_agent(instance_id: str) -> Optional[Agent]:
    """Helper directo: from src.agents.registry import get_agent"""
    return agent_registry.get_agent(instance_id)