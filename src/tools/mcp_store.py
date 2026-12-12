"""Persistencia local de servidores MCP.

Los servidores registrados desde la UI viven en `data/mcp_servers.json`.
El archivo incluye variables de entorno/cabeceras con tokens, por lo que
nunca se sirve tal cual al frontend: la API enmascara los valores sensibles.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List

from loguru import logger

from src.config.settings import settings

_LOCK = threading.Lock()
_VERSION = 1


def servers_path() -> Path:
    """Ruta efectiva del archivo de servidores MCP."""
    override = os.getenv("MCP_SERVERS_PATH")
    path = Path(override) if override else Path(settings.mcp_servers_path)
    return path


def load_servers() -> List[Dict[str, Any]]:
    """Carga la lista de servidores persistidos (tolerante a archivos corruptos)."""
    path = servers_path()
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("No se pudo leer {}: {}", path, exc)
        return []

    if isinstance(raw, dict):
        raw = raw.get("servers", [])
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict) and item.get("name")]


def save_servers(servers: List[Dict[str, Any]]) -> None:
    """Guarda la lista completa de forma atómica."""
    path = servers_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": _VERSION, "servers": servers}
    tmp = path.with_suffix(path.suffix + ".tmp")

    with _LOCK:
        tmp.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp.replace(path)


def upsert_server(server: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Inserta o reemplaza un servidor por nombre y persiste."""
    servers = load_servers()
    name = str(server.get("name", "")).strip()
    if not name:
        raise ValueError("El servidor MCP necesita un nombre")

    next_servers = [item for item in servers if item.get("name") != name]
    next_servers.append({**server, "name": name})
    next_servers.sort(key=lambda item: str(item.get("name", "")).lower())
    save_servers(next_servers)
    return next_servers


def delete_server(name: str) -> List[Dict[str, Any]]:
    """Elimina un servidor persistido."""
    servers = [item for item in load_servers() if item.get("name") != name]
    save_servers(servers)
    return servers
