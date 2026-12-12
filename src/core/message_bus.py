"""Message Bus - Pub/Sub local asíncrono para comunicación entre componentes.

Principios:
- Singleton: Una sola instancia global para todo el sistema
- Desacoplamiento: Publicadores no conocen suscriptores
- Async: No bloqueante, usa asyncio
- Typed: Eventos con estructura definida
"""
import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set
from collections import defaultdict
from loguru import logger


@dataclass(frozen=True)
class Event:
    """Evento inmutable que viaja por el bus."""
    topic: str
    payload: Dict[str, Any]
    event_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    timestamp: datetime = field(default_factory=datetime.utcnow)
    source: Optional[str] = None
    correlation_id: Optional[str] = None  # Para rastrear flujos relacionados

    def __str__(self) -> str:
        return f"Event({self.topic}, id={self.event_id}, payload_keys={list(self.payload.keys())})"


# Type alias para handlers
EventHandler = Callable[[Event], Any]
AsyncEventHandler = Callable[[Event], Awaitable[Any]]


class MessageBus:
    """Bus de mensajes Pub/Sub - Singleton pattern.

    Uso:
        message_bus.subscribe("crew.started", handler)
        await message_bus.publish("crew.started", {"crew_id": "123"})
    """

    _instance: Optional["MessageBus"] = None
    _initialized: bool = False

    def __new__(cls) -> "MessageBus":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._subscribers: Dict[str, List[EventHandler]] = defaultdict(list)
        self._async_subscribers: Dict[str, List[AsyncEventHandler]] = defaultdict(list)
        self._event_history: List[Event] = []
        self._max_history = 1000
        self._running = False
        self._loop = None  # loop principal (para despachar async desde threads)
        MessageBus._initialized = True
        logger.debug("MessageBus initialized (singleton)")

    # ============================================
    # Subscription Management
    # ============================================
    def subscribe(self, topic: str, handler: EventHandler) -> None:
        """Suscribe handler síncrono a topic."""
        self._subscribers[topic].append(handler)
        logger.debug(f"Subscribed sync handler to '{topic}' (total: {len(self._subscribers[topic])})")

    def subscribe_async(self, topic: str, handler: AsyncEventHandler) -> None:
        """Suscribe handler asíncrono a topic."""
        self._async_subscribers[topic].append(handler)
        logger.debug(f"Subscribed async handler to '{topic}' (total: {len(self._async_subscribers[topic])})")

    def unsubscribe(self, topic: str, handler: EventHandler) -> bool:
        """Desuscribe handler de topic. Retorna True si se encontró y eliminó."""
        if handler in self._subscribers[topic]:
            self._subscribers[topic].remove(handler)
            logger.debug(f"Unsubscribed handler from '{topic}'")
            return True
        return False

    def unsubscribe_async(self, topic: str, handler: AsyncEventHandler) -> bool:
        """Desuscribe handler async de topic."""
        if handler in self._async_subscribers[topic]:
            self._async_subscribers[topic].remove(handler)
            logger.debug(f"Unsubscribed async handler from '{topic}'")
            return True
        return False

    def clear_topic(self, topic: str) -> int:
        """Elimina todos los suscriptores de un topic. Retorna count eliminado."""
        sync_count = len(self._subscribers[topic])
        async_count = len(self._async_subscribers[topic])
        self._subscribers[topic].clear()
        self._async_subscribers[topic].clear()
        return sync_count + async_count

    def get_subscriber_count(self, topic: str) -> int:
        """Retorna número total de suscriptores para un topic."""
        return len(self._subscribers[topic]) + len(self._async_subscribers[topic])

    def get_topics(self) -> Set[str]:
        """Retorna todos los topics con suscriptores."""
        return set(self._subscribers.keys()) | set(self._async_subscribers.keys())

    # ============================================
    # Publishing
    # ============================================
    async def publish(self, topic: str, payload: Dict[str, Any], **kwargs) -> List[Any]:
        """Publica evento a todos los suscriptores (sync + async).

        Args:
            topic: Topic del evento
            payload: Diccionario con datos del evento
            **kwargs: Args extra para Event (source, correlation_id)

        Returns:
            Lista de resultados de handlers async (sync handlers retornan None en la lista)
        """
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            pass

        event = Event(topic=topic, payload=payload, **kwargs)
        self._add_to_history(event)

        logger.debug(f"Publishing {event} to {self.get_subscriber_count(topic)} subscribers")

        results = []

        # Ejecutar handlers síncronos (no await)
        for handler in self._subscribers[topic]:
            try:
                result = handler(event)
                results.append(result)
            except Exception as e:
                logger.error(f"Error in sync handler for '{topic}': {e}")
                results.append(e)

        # Ejecutar handlers asíncronos (await)
        async_tasks = []
        for handler in self._async_subscribers[topic]:
            task = asyncio.create_task(self._safe_async_handler(handler, event))
            async_tasks.append(task)

        if async_tasks:
            async_results = await asyncio.gather(*async_tasks, return_exceptions=True)
            results.extend(async_results)

        return results

    async def _safe_async_handler(self, handler: AsyncEventHandler, event: Event) -> Any:
        """Ejecuta handler async con manejo de errores."""
        try:
            return await handler(event)
        except Exception as e:
            logger.error(f"Error in async handler for '{event.topic}': {e}")
            return e

    def publish_sync(self, topic: str, payload: Dict[str, Any], **kwargs) -> List[Any]:
        """Versión síncrona (CLI, worker threads, código no-async).

        - Ejecuta handlers sync en el thread actual.
        - Si hay handlers async y el loop principal está vinculado (`bind_loop`),
          los despacha thread-safe con `run_coroutine_threadsafe` (fire-and-forget).
          Esto permite que WebSocket/metricas async reciban eventos publicados
          desde el thread de un crew.
        """
        event = Event(topic=topic, payload=payload, **kwargs)
        self._add_to_history(event)

        results = []
        for handler in self._subscribers[topic]:
            try:
                results.append(handler(event))
            except Exception as e:
                logger.error(f"Error in sync handler for '{topic}': {e}")
                results.append(e)

        loop = self._loop
        if self._async_subscribers[topic] and loop is not None and loop.is_running():
            for handler in self._async_subscribers[topic]:
                try:
                    asyncio.run_coroutine_threadsafe(
                        self._safe_async_handler(handler, event), loop
                    )
                except Exception as e:
                    logger.error(f"Error despachando async handler para '{topic}': {e}")

        return results

    def bind_loop(self, loop) -> None:
        """Vincula el event loop principal para despachar async desde threads."""
        self._loop = loop
        logger.debug("MessageBus bound to main event loop")

    # ============================================
    # History & Debugging
    # ============================================
    def _add_to_history(self, event: Event) -> None:
        """Añade evento al historial (con límite)."""
        self._event_history.append(event)
        if len(self._event_history) > self._max_history:
            self._event_history.pop(0)

    def get_history(self, topic: Optional[str] = None, limit: int = 100) -> List[Event]:
        """Retorna historial de eventos, opcionalmente filtrado por topic."""
        events = self._event_history
        if topic:
            events = [e for e in events if e.topic == topic]
        return events[-limit:]

    def clear_history(self) -> None:
        """Limpia historial de eventos."""
        self._event_history.clear()

    # ============================================
    # Lifecycle
    # ============================================
    async def start(self) -> None:
        """Inicia el bus y vincula el loop principal."""
        self._running = True
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        logger.info("MessageBus started")

    async def stop(self) -> None:
        """Detiene el bus.

        IMPORTANTE: NO limpia suscriptores. Las suscripciones son wiring de
        componentes (métricas, WebSocket) y deben sobrevivir a un stop/start
        dentro del mismo proceso (tests con TestClient, reload in-process).
        """
        self._running = False
        logger.info("MessageBus stopped (subscriptions preserved)")

    @property
    def is_running(self) -> bool:
        return self._running


# ============================================
# Instancia global singleton
# ============================================
message_bus = MessageBus()


# ============================================
# Topic Constants (para evitar typos)
# ============================================
class Topics:
    """Constantes de topics estándar del sistema."""
    # Crew lifecycle
    CREW_STARTED = "crew.started"
    CREW_RUNNING = "crew.running"
    CREW_COMPLETED = "crew.completed"
    CREW_FAILED = "crew.failed"
    CREW_STEP_STARTED = "crew.step.started"
    CREW_STEP_COMPLETED = "crew.step.completed"

    # Agent lifecycle
    AGENT_CREATED = "agent.created"
    AGENT_STARTED = "agent.started"
    AGENT_COMPLETED = "agent.completed"
    AGENT_ERROR = "agent.error"

    # Direct agent-to-agent calls (@mentions)
    AGENT_CALL_STARTED = "agent.call.started"
    AGENT_CALL_COMPLETED = "agent.call.completed"
    AGENT_CALL_FAILED = "agent.call.failed"

    # Task lifecycle
    TASK_STARTED = "task.started"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"

    # Tool usage
    TOOL_CALLED = "tool.called"
    TOOL_COMPLETED = "tool.completed"
    TOOL_ERROR = "tool.error"

    # LLM usage (tokens)
    LLM_TOKENS_USED = "llm.tokens.used"

    # MCP
    MCP_CONNECTED = "mcp.connected"
    MCP_DISCONNECTED = "mcp.disconnected"
    MCP_TOOLS_DISCOVERED = "mcp.tools.discovered"
    MCP_TOOL_CALLED = "mcp.tool.called"

    # System
    SYSTEM_HEALTH_CHECK = "system.health_check"
    SYSTEM_SHUTDOWN = "system.shutdown"