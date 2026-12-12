"""Tools de integración para servicios externos configurados en Conexiones.

Son tools de solo lectura por defecto. El token nunca se pasa al LLM: la tool
lo recupera en el backend desde `data/service_connections.json`.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

from crewai.tools import tool

from src.config import service_connections


def _request(
    service: str,
    method: str,
    path: str,
    params: Optional[Dict[str, Any]] = None,
    body: Optional[Any] = None,
) -> str:
    try:
        result = service_connections.request(
            service, method, path, params=params, body=body
        )
    except service_connections.ServiceConnectionError as exc:
        return json.dumps(
            {"ok": False, "service": service, "error": str(exc)},
            ensure_ascii=False,
        )
    except Exception as exc:  # noqa: BLE001 - el agente debe ver el error
        return json.dumps(
            {"ok": False, "service": service, "error": str(exc)},
            ensure_ascii=False,
        )
    return json.dumps({"ok": True, "service": service, "data": result}, ensure_ascii=False)


@tool("service_connections")
def service_connections_list() -> str:
    """Lista las conexiones externas habilitadas y sus tools disponibles.

    Úsala antes de llamar a un servicio para saber qué conexiones existen.
    """
    public = service_connections.get_public_config()["connections"]
    items = [
        {
            "id": key,
            "label": value["label"],
            "enabled": value["enabled"],
            "tools": value["tools"],
        }
        for key, value in public.items()
    ]
    return json.dumps(items, ensure_ascii=False)


@tool("service_request")
def service_request(
    connection: str,
    method: str,
    path: str,
    query: Optional[Dict[str, Any]] = None,
    body: Optional[Any] = None,
) -> str:
    """Hace una petición HTTP autenticada a una conexión externa guardada.

    Args:
        connection: ID de la conexión (google_drive, figma, canva, custom).
        method: Por ahora solo GET (las integraciones son de solo lectura).
        path: Ruta relativa a la base URL, empezando por /.
        query: Parámetros de query string (opcional).
        body: Reservado para escritura futura (no usar todavía).
    """
    if str(method).upper() != "GET":
        return json.dumps(
            {
                "ok": False,
                "error": "Las conexiones externas son de solo lectura por ahora; usa GET.",
            },
            ensure_ascii=False,
        )
    return _request(connection, method, path, params=query, body=body)


@tool("drive_list_files")
def drive_list_files(query: str = "", page_size: int = 20) -> str:
    """Lista archivos de Google Drive. Filtra con sintaxis de búsqueda de Drive.

    Args:
        query: Consulta Drive, ej. "name contains 'acta'" o "mimeType='application/pdf'".
        page_size: Número de resultados (1-100).
    """
    params: Dict[str, Any] = {
        "pageSize": max(1, min(int(page_size or 20), 100)),
        "fields": "files(id,name,mimeType,modifiedTime,webViewLink),nextPageToken",
    }
    if query.strip():
        params["q"] = query.strip()
    return _request("google_drive", "GET", "/files", params=params)


@tool("drive_get_file")
def drive_get_file(file_id: str) -> str:
    """Obtiene metadatos de un archivo de Google Drive por su ID.

    Args:
        file_id: ID del archivo de Drive.
    """
    return _request(
        "google_drive",
        "GET",
        f"/files/{file_id}",
        params={
            "fields": "id,name,mimeType,size,modifiedTime,webViewLink,parents"
        },
    )


@tool("figma_get_file")
def figma_get_file(file_key: str, depth: int = 2) -> str:
    """Obtiene la estructura de un archivo de Figma (nodos y metadatos).

    Args:
        file_key: Clave del archivo, tomada de la URL de Figma.
        depth: Profundidad del árbol de nodos (1-4 recomendado).
    """
    return _request(
        "figma",
        "GET",
        f"/files/{file_key}",
        params={"depth": max(1, min(int(depth or 2), 4))},
    )


@tool("figma_list_comments")
def figma_list_comments(file_key: str) -> str:
    """Lista los comentarios de un archivo de Figma.

    Args:
        file_key: Clave del archivo, tomada de la URL de Figma.
    """
    return _request("figma", "GET", f"/files/{file_key}/comments")


@tool("canva_list_designs")
def canva_list_designs(continuation: str = "") -> str:
    """Lista los diseños de Canva del usuario.

    Args:
        continuation: Token de paginación devuelto por una llamada anterior.
    """
    params: Dict[str, Any] = {}
    if continuation.strip():
        params["continuation"] = continuation.strip()
    return _request("canva", "GET", "/designs", params=params)


@tool("canva_get_design")
def canva_get_design(design_id: str) -> str:
    """Obtiene metadatos de un diseño de Canva por su ID.

    Args:
        design_id: ID del diseño de Canva.
    """
    return _request("canva", "GET", f"/designs/{design_id}")


SERVICE_TOOLS = {
    "service_connections": service_connections_list,
    "service_request": service_request,
    "drive_list_files": drive_list_files,
    "drive_get_file": drive_get_file,
    "figma_get_file": figma_get_file,
    "figma_list_comments": figma_list_comments,
    "canva_list_designs": canva_list_designs,
    "canva_get_design": canva_get_design,
}
