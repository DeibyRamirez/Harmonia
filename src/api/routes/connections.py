"""API Routes - Conexiones a servicios externos (Drive, Figma, Canva, REST)."""
from __future__ import annotations

from typing import Dict, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.config.service_connections import (
    SERVICES,
    ServiceConnectionError,
    get_public_config,
    reset_connection,
    save_connection,
    test_connection,
)

router = APIRouter(prefix="/connections", tags=["connections"])


class ConnectionUpdate(BaseModel):
    base_url: Optional[str] = None
    test_path: Optional[str] = None
    test_params: Optional[Dict[str, str]] = None
    api_key: Optional[str] = Field(
        None, description="Vacío/omitido = conservar el token guardado"
    )
    clear_key: bool = False
    enabled: Optional[bool] = None
    headers: Optional[Dict[str, str]] = None


@router.get("")
def list_connections():
    """Conexiones públicas; los tokens se devuelven enmascarados."""
    return get_public_config()


@router.get("/services")
def list_services():
    return list(SERVICES.values())


@router.put("/{service}")
def update_connection(service: str, update: ConnectionUpdate):
    try:
        result = save_connection(
            service, update.model_dump(exclude_none=True)
        )
    except ServiceConnectionError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {
        "connection": result,
        **get_public_config(),
    }


@router.delete("/{service}")
def reset_service_connection(service: str):
    try:
        result = reset_connection(service)
    except ServiceConnectionError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"connection": result, **get_public_config()}


@router.post("/{service}/test")
def test_service_connection(service: str):
    if service not in SERVICES:
        raise HTTPException(404, f"Servicio desconocido: {service}")
    return test_connection(service)
