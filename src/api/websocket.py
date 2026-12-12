"""WebSocket - Tiempo real para logs, progreso y eventos del sistema."""
import asyncio
import re
from typing import Dict, Optional, Set
from urllib.parse import urlparse

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from loguru import logger

from src.core.message_bus import Topics, message_bus

router = APIRouter(prefix="/ws", tags=["websocket"])

_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def is_allowed_origin(origin: Optional[str], host: Optional[str] = None) -> bool:
    """Permite clientes nativos (sin Origin) y páginas servidas en loopback.

    También permite same-origin cuando la API se expone deliberadamente en LAN
    (`--host 0.0.0.0`): el Origin debe coincidir con el Host de la petición.
    Un sitio remoto no puede abrir el WebSocket local ni leer los eventos del
    sistema; el navegador envía su Origin y aquí se rechaza.
    """
    if not origin:
        return True
    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"}:
        return False
    hostname = (parsed.hostname or "").lower()
    if hostname in {"localhost", "127.0.0.1", "::1"}:
        return True
    if not host:
        return False
    request_host = host.rsplit(":", 1)[0].strip("[]").lower()
    return hostname == request_host


def is_valid_client_id(client_id: str) -> bool:
    """Evita IDs gigantes o inyección de líneas en logs."""
    return bool(_CLIENT_ID_RE.fullmatch(client_id or ""))


class ConnectionManager:
    """Gestor de conexiones WebSocket activas."""

    def __init__(self):
        self.active_connections: Dict[str, Set[WebSocket]] = {}
        self._subscriptions: Dict[WebSocket, Set[str]] = {}

    async def connect(self, websocket: WebSocket, client_id: str):
        """Acepta conexión y registra cliente."""
        await websocket.accept()
        if client_id not in self.active_connections:
            self.active_connections[client_id] = set()
        self.active_connections[client_id].add(websocket)
        self._subscriptions[websocket] = set()
        logger.info(f"WebSocket connected: {client_id}")

    def disconnect(self, websocket: WebSocket, client_id: str):
        """Desconecta y limpia."""
        if client_id in self.active_connections:
            self.active_connections[client_id].discard(websocket)
            if not self.active_connections[client_id]:
                del self.active_connections[client_id]
        self._subscriptions.pop(websocket, None)
        logger.info(f"WebSocket disconnected: {client_id}")

    async def subscribe(self, websocket: WebSocket, topics: list[str]):
        """Suscribe cliente a topics."""
        self._subscriptions[websocket].update(topics)
        logger.debug(f"Client subscribed to: {topics}")

    async def unsubscribe(self, websocket: WebSocket, topics: list[str]):
        """Desuscribe cliente de topics."""
        if websocket in self._subscriptions:
            self._subscriptions[websocket].difference_update(topics)

    async def send_personal_message(self, message: dict, websocket: WebSocket):
        """Envía mensaje a un cliente específico."""
        try:
            await websocket.send_json(message)
        except Exception as e:
            logger.error(f"Error sending to websocket: {e}")

    async def broadcast(self, message: dict, topic: Optional[str] = None):
        """Broadcast a todos los clientes suscritos al topic."""
        if topic:
            # Filtrar clientes suscritos al topic
            for ws, subs in self._subscriptions.items():
                if topic in subs or "*" in subs:
                    await self.send_personal_message(message, ws)
        else:
            # Broadcast a todos
            for client_id, connections in self.active_connections.items():
                for ws in connections:
                    await self.send_personal_message(message, ws)

    def get_connection_count(self) -> int:
        return sum(len(conns) for conns in self.active_connections.values())


manager = ConnectionManager()


# ============================================
# Message Bus Integration
# ============================================
async def _message_bus_listener(event):
    """Listener del message bus que reenvía a WebSocket."""
    # Convertir Event a dict para JSON
    message = {
        "type": "event",
        "topic": event.topic,
        "payload": event.payload,
        "event_id": event.event_id,
        "timestamp": event.timestamp.isoformat() if event.timestamp else None,
        "source": event.source,
        "correlation_id": event.correlation_id,
    }

    # Un solo broadcast: `broadcast` ya incluye clientes suscritos a "*"
    await manager.broadcast(message, topic=event.topic)


# Registrar listener al importar
message_bus.subscribe_async(Topics.CREW_STARTED, _message_bus_listener)
message_bus.subscribe_async(Topics.CREW_RUNNING, _message_bus_listener)
message_bus.subscribe_async(Topics.CREW_COMPLETED, _message_bus_listener)
message_bus.subscribe_async(Topics.CREW_FAILED, _message_bus_listener)
message_bus.subscribe_async(Topics.CREW_STEP_STARTED, _message_bus_listener)
message_bus.subscribe_async(Topics.CREW_STEP_COMPLETED, _message_bus_listener)
message_bus.subscribe_async(Topics.AGENT_STARTED, _message_bus_listener)
message_bus.subscribe_async(Topics.AGENT_COMPLETED, _message_bus_listener)
message_bus.subscribe_async(Topics.AGENT_ERROR, _message_bus_listener)
message_bus.subscribe_async(Topics.AGENT_CALL_STARTED, _message_bus_listener)
message_bus.subscribe_async(Topics.AGENT_CALL_COMPLETED, _message_bus_listener)
message_bus.subscribe_async(Topics.AGENT_CALL_FAILED, _message_bus_listener)
message_bus.subscribe_async(Topics.TASK_STARTED, _message_bus_listener)
message_bus.subscribe_async(Topics.TASK_COMPLETED, _message_bus_listener)
message_bus.subscribe_async(Topics.TASK_FAILED, _message_bus_listener)
message_bus.subscribe_async(Topics.TOOL_CALLED, _message_bus_listener)
message_bus.subscribe_async(Topics.TOOL_COMPLETED, _message_bus_listener)
message_bus.subscribe_async(Topics.TOOL_ERROR, _message_bus_listener)
message_bus.subscribe_async(Topics.MCP_CONNECTED, _message_bus_listener)
message_bus.subscribe_async(Topics.MCP_DISCONNECTED, _message_bus_listener)
message_bus.subscribe_async(Topics.MCP_TOOLS_DISCOVERED, _message_bus_listener)
message_bus.subscribe_async(Topics.SYSTEM_HEALTH_CHECK, _message_bus_listener)


# ============================================
# WebSocket Endpoint
# ============================================
@router.websocket("/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    """Endpoint WebSocket principal.

    Protocolo:
    - Cliente envía: {"action": "subscribe", "topics": ["crew.*", "agent.*"]}
    - Cliente envía: {"action": "unsubscribe", "topics": ["crew.*"]}
    - Cliente envía: {"action": "ping"} -> Responde {"type": "pong"}
    - Servidor envía: {"type": "event", "topic": "...", "payload": {...}}
    """
    origin = websocket.headers.get("origin")
    host = websocket.headers.get("host")
    if not is_valid_client_id(client_id) or not is_allowed_origin(origin, host):
        logger.warning(
            "WebSocket rejected: client_id={!r} origin={!r} host={!r}",
            client_id,
            origin,
            host,
        )
        await websocket.close(code=1008)
        return

    await manager.connect(websocket, client_id)

    try:
        # Enviar bienvenida
        await manager.send_personal_message({
            "type": "welcome",
            "client_id": client_id,
            "server_time": asyncio.get_event_loop().time(),
            "available_topics": list(Topics.__dict__.values())[:20],  # Primeros 20
        }, websocket)

        while True:
            # Recibir mensaje del cliente
            data = await websocket.receive_json()

            action = data.get("action")

            if action == "subscribe":
                topics = data.get("topics", [])
                await manager.subscribe(websocket, topics)
                await manager.send_personal_message({
                    "type": "subscribed",
                    "topics": topics,
                }, websocket)

            elif action == "unsubscribe":
                topics = data.get("topics", [])
                await manager.unsubscribe(websocket, topics)
                await manager.send_personal_message({
                    "type": "unsubscribed",
                    "topics": topics,
                }, websocket)

            elif action == "ping":
                await manager.send_personal_message({
                    "type": "pong",
                    "timestamp": asyncio.get_event_loop().time(),
                }, websocket)

            elif action == "get_status":
                # Snapshot de estado actual
                from src.core.persistence import persistence
                stats = await persistence.get_stats()
                await manager.send_personal_message({
                    "type": "status",
                    "stats": stats,
                    "connections": manager.get_connection_count(),
                }, websocket)

            else:
                await manager.send_personal_message({
                    "type": "error",
                    "message": f"Acción desconocida: {action}",
                }, websocket)

    except WebSocketDisconnect:
        manager.disconnect(websocket, client_id)
    except Exception as e:
        logger.error(f"WebSocket error for {client_id}: {e}")
        manager.disconnect(websocket, client_id)


# ============================================
# Health/Status Endpoints (REST)
# ============================================
@router.get("/connections")
def get_connections():
    """Estado de conexiones WebSocket."""
    return {
        "total_connections": manager.get_connection_count(),
        "clients": {
            client_id: len(conns)
            for client_id, conns in manager.active_connections.items()
        },
    }