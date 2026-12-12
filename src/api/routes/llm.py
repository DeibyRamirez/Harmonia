"""API Routes - Configuración de proveedores LLM (Ollama + cloud)."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.config.llm_providers import (
    PROVIDERS,
    SLOTS,
    effective_model,
    get_connection,
    get_profile,
    get_public_config,
    provider_env_key,
    reset_config,
    save_config,
    save_connections,
)
from src.config.llms import LLMConfig, check_llm_health
from src.config.model_catalog import get_model_catalog, invalidate_catalog
from src.agents.registry import agent_registry

router = APIRouter(prefix="/llm", tags=["llm"])


class LLMProfileUpdate(BaseModel):
    provider: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = Field(
        None, description="Vacío/omitido = conservar la key guardada"
    )
    clear_key: bool = Field(False, description="Borrar la API key guardada")
    temperature: Optional[float] = Field(None, ge=0.0, le=1.5)
    max_tokens: Optional[int] = Field(None, ge=64, le=32000)
    timeout: Optional[int] = Field(None, ge=10, le=1800)


class LLMConnectionUpdate(BaseModel):
    base_url: Optional[str] = None
    api_key: Optional[str] = Field(
        None, description="Vacío/omitido = conservar la key guardada"
    )
    clear_key: bool = Field(False, description="Borrar la API key guardada")
    image_endpoint: Optional[str] = Field(
        None, description="Ruta de generación de imágenes (ej. /images/generations)"
    )
    video_endpoint: Optional[str] = Field(
        None, description="Ruta de generación de vídeo (ej. /videos)"
    )


class LLMConfigUpdate(BaseModel):
    profiles: Dict[str, LLMProfileUpdate] = Field(default_factory=dict)
    connections: Dict[str, LLMConnectionUpdate] = Field(default_factory=dict)


class LLMTestRequest(BaseModel):
    slot: str = Field("fast", description="fast | reasoning | code | embedding")
    provider: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None
    api_key: Optional[str] = None
    temperature: float = Field(0.0, ge=0.0, le=1.5)
    max_tokens: int = Field(16, ge=4, le=256)
    timeout: int = Field(45, ge=10, le=180)


@router.get("/config")
def get_llm_config():
    """Configuración pública (API keys enmascaradas)."""
    return get_public_config()


@router.get("/providers")
def get_llm_providers():
    """Presets de proveedores soportados."""
    return [
        {
            "id": key,
            "label": preset["label"],
            "base_url": preset["base_url"],
            "requires_key": preset["requires_key"],
            "help": preset["help"],
            "models": preset["models"],
        }
        for key, preset in PROVIDERS.items()
    ]


@router.get("/models")
async def get_models_catalog(force: bool = False):
    """Catálogo de modelos: Ollama local + modelos de proveedores configurados."""
    return await asyncio.to_thread(get_model_catalog, force)


@router.put("/config")
def update_llm_config(request: LLMConfigUpdate):
    """Guarda conexiones y perfiles; limpia caches de LLM/catálogo."""
    try:
        if request.connections:
            save_connections(
                {
                    provider: values.model_dump(exclude_none=True)
                    for provider, values in request.connections.items()
                }
            )
        if request.profiles:
            save_config(
                {
                    "profiles": {
                        slot: values.model_dump(exclude_none=True)
                        for slot, values in request.profiles.items()
                    }
                }
            )
        LLMConfig.clear_cache()
        agent_registry.clear_instances()
        invalidate_catalog()
        return get_public_config()
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/reset")
def reset_llm_config():
    """Restaura defaults locales (Ollama) y borra claves guardadas."""
    result = reset_config()
    LLMConfig.clear_cache()
    agent_registry.clear_instances()
    invalidate_catalog()
    return result


@router.get("/health")
async def llm_health():
    """Salud de los slots LLM (local y cloud configurado)."""
    return await asyncio.to_thread(check_llm_health, False)


@router.post("/test")
async def test_llm(request: LLMTestRequest):
    """Prueba una conexión real con un modelo (sin guardar cambios).

    Permite validar credenciales/modelo antes de guardar la configuración.
    """
    if request.slot not in SLOTS:
        raise HTTPException(400, f"Slot inválido: {request.slot}")

    saved = get_profile(request.slot)
    provider = request.provider or str(saved.get("provider", "ollama"))
    if provider not in PROVIDERS:
        raise HTTPException(400, f"Proveedor inválido: {provider}")

    model = (request.model or str(saved.get("model", ""))).strip()
    if not model:
        raise HTTPException(400, "El modelo es obligatorio para probar")

    same_provider = provider == str(saved.get("provider", ""))
    if same_provider:
        base_url = (request.base_url or str(saved.get("base_url", ""))).strip()
    else:
        base_url = (request.base_url or "").strip()
    if not base_url:
        base_url = get_connection(provider)["base_url"] or PROVIDERS[provider]["base_url"]

    api_key = (request.api_key or "").strip()
    if not api_key and same_provider:
        api_key = str(saved.get("api_key") or "").strip()
    if not api_key:
        api_key = get_connection(provider)["api_key"]
    if not api_key:
        api_key = provider_env_key(provider)

    if PROVIDERS[provider]["requires_key"] and not api_key:
        raise HTTPException(400, f"Falta API key para {PROVIDERS[provider]['label']}")

    params: Dict[str, Any] = {
        "model": effective_model(provider, model),
        "temperature": request.temperature,
        "max_tokens": request.max_tokens,
        "timeout": request.timeout,
    }
    if base_url:
        params["api_base"] = base_url.rstrip("/")
    if api_key:
        params["api_key"] = api_key
    provider_headers = LLMConfig.get_provider_headers(provider)
    if provider_headers:
        params["extra_headers"] = provider_headers

    def _run() -> Dict[str, Any]:
        from litellm import completion

        started = time.time()
        resp = completion(
            messages=[
                {
                    "role": "user",
                    "content": "Responde únicamente con la palabra OK.",
                }
            ],
            **params,
        )
        elapsed = round(time.time() - started, 2)
        text = resp.choices[0].message.content if resp.choices else ""
        return {
            "ok": True,
            "slot": request.slot,
            "provider": provider,
            "model": params["model"],
            "latency_seconds": elapsed,
            "reply": str(text or "").strip()[:200],
        }

    try:
        return await asyncio.to_thread(_run)
    except Exception as e:
        raise HTTPException(502, f"No se pudo conectar: {e}")
