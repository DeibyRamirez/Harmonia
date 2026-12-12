"""Conexiones a servicios externos (Drive, Figma, Canva y REST custom).

Guarda tokens/API keys localmente, los enmascara para la UI y expone un
cliente HTTP que usan las tools de integración. No implementa OAuth todavía:
el usuario pega un token de acceso o una API key válida.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from loguru import logger

from src.config.settings import settings

MASK = "••••••••"
SENSITIVE_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "AUTH", "COOKIE")


class ServiceConnectionError(Exception):
    """Error de configuración o de la API externa."""

    def __init__(
        self, message: str, status_code: Optional[int] = None, preview: str = ""
    ):
        super().__init__(message)
        self.status_code = status_code
        self.preview = preview


SERVICES: Dict[str, Dict[str, Any]] = {
    "google_drive": {
        "id": "google_drive",
        "label": "Google Drive",
        "description": "Leer archivos y metadatos del Drive del usuario.",
        "base_url": "https://www.googleapis.com/drive/v3",
        "auth_type": "bearer",
        "auth_header": "",
        "requires_key": True,
        "test_path": "/about",
        "test_params": {"fields": "user"},
        "tools": ["drive_list_files", "drive_get_file"],
        "help": (
            "Usa un access token OAuth2 con scope drive.readonly o drive.file. "
            "Para probar rápido: OAuth 2.0 Playground de Google. Los tokens "
            "caducan; el refresco automático aún no está implementado."
        ),
    },
    "figma": {
        "id": "figma",
        "label": "Figma",
        "description": "Consultar archivos, nodos y comentarios de Figma.",
        "base_url": "https://api.figma.com/v1",
        "auth_type": "header",
        "auth_header": "X-Figma-Token",
        "requires_key": True,
        "test_path": "/me",
        "test_params": {},
        "tools": ["figma_get_file", "figma_list_comments"],
        "help": (
            "Crea un Personal Access Token en Figma → Settings → Security. "
            "El token se envía en la cabecera X-Figma-Token."
        ),
    },
    "canva": {
        "id": "canva",
        "label": "Canva",
        "description": "Listar y consultar diseños de Canva.",
        "base_url": "https://api.canva.com/rest/v1",
        "auth_type": "bearer",
        "auth_header": "",
        "requires_key": True,
        "test_path": "/users/me",
        "test_params": {},
        "tools": ["canva_list_designs", "canva_get_design"],
        "help": (
            "Usa un access token de Canva Connect API (OAuth2). "
            "Necesita scopes de lectura de diseños; el refresco automático "
            "de tokens aún no está implementado."
        ),
    },
    "custom": {
        "id": "custom",
        "label": "API REST personalizada",
        "description": "Cualquier API con bearer token o sin autenticación.",
        "base_url": "https://api.ejemplo.com",
        "auth_type": "bearer",
        "auth_header": "Authorization",
        "requires_key": False,
        "test_path": "/",
        "test_params": {},
        "tools": ["service_request"],
        "help": (
            "Configura una base URL y un token. La tool service_request permite "
            "hacer GET (solo lectura) a rutas relativas de esa API."
        ),
    },
}


def connections_path() -> Path:
    override = os.getenv("SERVICE_CONNECTIONS_PATH")
    return (
        Path(override)
        if override
        else Path(settings.data_dir) / "service_connections.json"
    )


def _defaults() -> Dict[str, Dict[str, Any]]:
    result: Dict[str, Dict[str, Any]] = {}
    for key, preset in SERVICES.items():
        result[key] = {
            "id": key,
            "service": key,
            "label": preset["label"],
            "base_url": preset["base_url"],
            "auth_type": preset["auth_type"],
            "auth_header": preset.get("auth_header", ""),
            "test_path": preset.get("test_path", "/"),
            "test_params": dict(preset.get("test_params", {})),
            "api_key": "",
            "enabled": False,
            "headers": {},
            "updated_at": None,
        }
    return result


def load_connections() -> Dict[str, Dict[str, Any]]:
    connections = _defaults()
    path = connections_path()
    if not path.exists():
        return connections
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("No se pudo leer {}: {}", path, exc)
        return connections
    saved = raw.get("connections", raw) if isinstance(raw, dict) else {}
    if not isinstance(saved, dict):
        return connections
    for key, values in saved.items():
        if key not in connections or not isinstance(values, dict):
            continue
        connections[key].update(
            {field: values[field] for field in values if field in connections[key]}
        )
    return connections


def save_connections(connections: Dict[str, Dict[str, Any]]) -> None:
    path = connections_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "connections": connections}
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    tmp.replace(path)


def get_connection(service: str) -> Dict[str, Any]:
    if service not in SERVICES:
        raise ServiceConnectionError(f"Servicio desconocido: {service}")
    return load_connections()[service]


def _mask(value: str) -> str:
    return MASK if value else ""


def _hint(value: str) -> Optional[str]:
    if not value:
        return None
    return f"…{value[-4:]}" if len(value) > 4 else "…"


def get_public_config() -> Dict[str, Any]:
    connections = load_connections()
    public: Dict[str, Any] = {}
    for key, connection in connections.items():
        preset = SERVICES[key]
        public[key] = {
            "id": key,
            "service": key,
            "label": preset["label"],
            "description": preset["description"],
            "base_url": connection.get("base_url", preset["base_url"]),
            "auth_type": connection.get("auth_type", preset["auth_type"]),
            "auth_header": connection.get("auth_header", ""),
            "requires_key": preset["requires_key"],
            "test_path": connection.get("test_path", "/"),
            "test_params": connection.get("test_params", {}),
            "tools": preset["tools"],
            "help": preset["help"],
            "enabled": bool(connection.get("enabled", False)),
            "api_key_set": bool(connection.get("api_key")),
            "api_key_hint": _hint(str(connection.get("api_key", ""))),
            "headers": {
                name: (_mask(value) if _is_sensitive(name) else value)
                for name, value in (connection.get("headers") or {}).items()
            },
            "updated_at": connection.get("updated_at"),
        }
    return {
        "connections": public,
        "services": list(SERVICES.values()),
        "path": str(connections_path()),
    }


def _is_sensitive(name: str) -> bool:
    upper = name.upper()
    return any(marker in upper for marker in SENSITIVE_MARKERS)


def _merge_headers(
    incoming: Dict[str, str], existing: Dict[str, str]
) -> Dict[str, str]:
    merged: Dict[str, str] = {}
    for key, value in incoming.items():
        if value == MASK and key in existing:
            merged[key] = existing[key]
        elif value != MASK:
            merged[key] = value
    return merged


def save_connection(service: str, values: Dict[str, Any]) -> Dict[str, Any]:
    if service not in SERVICES:
        raise ServiceConnectionError(f"Servicio desconocido: {service}")
    connections = load_connections()
    current = connections[service]
    preset = SERVICES[service]

    if "base_url" in values and values["base_url"] is not None:
        current["base_url"] = str(values["base_url"]).strip()
    if "test_path" in values and values["test_path"] is not None:
        current["test_path"] = str(values["test_path"]).strip() or "/"
    if "test_params" in values and isinstance(values["test_params"], dict):
        current["test_params"] = {
            str(key): str(value) for key, value in values["test_params"].items()
        }
    if "enabled" in values:
        current["enabled"] = bool(values["enabled"])
    if "headers" in values and isinstance(values["headers"], dict):
        current["headers"] = _merge_headers(
            {str(key): str(value) for key, value in values["headers"].items()},
            current.get("headers") or {},
        )
    if values.get("clear_key"):
        current["api_key"] = ""
    elif values.get("api_key"):
        key = str(values["api_key"]).strip()
        if key and key != MASK:
            current["api_key"] = key

    if not current.get("base_url"):
        raise ServiceConnectionError("La base URL no puede estar vacía")
    if (
        current.get("enabled")
        and preset["requires_key"]
        and not current.get("api_key")
    ):
        raise ServiceConnectionError(
            "Activa la conexión solo después de guardar el token/API key"
        )

    current["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    connections[service] = current
    save_connections(connections)
    return get_public_config()["connections"][service]


def reset_connection(service: str) -> Dict[str, Any]:
    if service not in SERVICES:
        raise ServiceConnectionError(f"Servicio desconocido: {service}")
    connections = load_connections()
    defaults = _defaults()
    connections[service] = defaults[service]
    save_connections(connections)
    return get_public_config()["connections"][service]


def _auth_headers(connection: Dict[str, Any]) -> Dict[str, str]:
    headers = {
        "Accept": "application/json",
        **{
            str(key): str(value)
            for key, value in (connection.get("headers") or {}).items()
        },
    }
    token = str(connection.get("api_key") or "")
    auth_type = connection.get("auth_type", "bearer")
    if not token:
        return headers
    if auth_type == "bearer":
        headers["Authorization"] = f"Bearer {token}"
    elif auth_type == "header":
        header_name = connection.get("auth_header") or "Authorization"
        headers[header_name] = token
    return headers


def request(
    service: str,
    method: str,
    path: str,
    params: Optional[Dict[str, Any]] = None,
    body: Optional[Any] = None,
    timeout: int = 30,
    require_enabled: bool = True,
) -> Any:
    """Hace una petición autenticada a una conexión guardada."""
    connection = get_connection(service)
    if require_enabled and not connection.get("enabled"):
        raise ServiceConnectionError(
            f"La conexión '{service}' está deshabilitada. Actívala en Conexiones."
        )
    base_url = str(connection.get("base_url") or "").rstrip("/")
    if not base_url:
        raise ServiceConnectionError(f"La conexión '{service}' no tiene base URL")
    if "://" in path:
        raise ServiceConnectionError("La ruta debe ser relativa, sin http(s)://")
    url = f"{base_url}/{path.lstrip('/')}"
    headers = _auth_headers(connection)

    try:
        response = httpx.request(
            method.upper(),
            url,
            headers=headers,
            params=params or None,
            json=body if body is not None else None,
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.HTTPError as exc:
        raise ServiceConnectionError(f"No se pudo conectar: {exc}") from exc

    if response.status_code >= 400:
        preview = response.text[:1000]
        raise ServiceConnectionError(
            f"HTTP {response.status_code} de {service}: {preview}",
            status_code=response.status_code,
            preview=preview,
        )

    content_type = response.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            return response.json()
        except ValueError:
            return response.text
    return response.text[:20000]


def test_connection(service: str) -> Dict[str, Any]:
    connection = get_connection(service)
    started = time.time()
    try:
        result = request(
            service,
            "GET",
            str(connection.get("test_path") or "/"),
            params=connection.get("test_params") or {},
            timeout=20,
            require_enabled=False,
        )
        latency = round(time.time() - started, 2)
        preview = json.dumps(result, ensure_ascii=False)[:800] if not isinstance(
            result, str
        ) else result[:800]
        return {
            "ok": True,
            "status_code": 200,
            "latency_seconds": latency,
            "preview": preview,
        }
    except ServiceConnectionError as exc:
        return {
            "ok": False,
            "status_code": exc.status_code,
            "latency_seconds": round(time.time() - started, 2),
            "error": str(exc),
            "preview": exc.preview,
        }
