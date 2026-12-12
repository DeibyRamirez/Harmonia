"""Catálogo de modelos disponibles: Ollama local + proveedores cloud.

Se consulta bajo demanda y se cachea para que el desplegable del chat sea
rápido. No expone API keys.
"""
from __future__ import annotations

import copy
import time
from typing import Any, Dict, List, Optional

import requests

from src.config.llm_providers import (
    PROVIDERS,
    SLOTS,
    effective_model,
    get_all_profiles,
    get_connection,
    provider_connection_key,
)
from src.config.model_kinds import detect_model_kind
from src.config.settings import settings

_CACHE_TTL = 90.0
_cache: Dict[str, Any] = {"ts": 0.0, "result": None}

_EXCLUDE = (
    "embed",
    "rerank",
    "guard",
    "safety",
    "decision",
    "systemone",
    "ocr",
)


def _is_chat_model(model_id: str) -> bool:
    """Compatibilidad: modelos visibles en el catálogo (chat o media)."""
    value = model_id.lower()
    return not any(token in value for token in _EXCLUDE)


def _is_catalog_model(model_id: str) -> bool:
    if not _is_chat_model(model_id):
        return False
    return detect_model_kind(model_id) in ("chat", "image", "video")


def _models_url(provider: str, base_url: str) -> str:
    base = (base_url or "").rstrip("/")
    if provider == "opencode":
        # Chat base: https://opencode.ai/inference/go/openai/v1
        # Models:   https://opencode.ai/inference/go/v1/models
        if "/openai/v1" in base:
            return base.split("/openai/v1")[0] + "/v1/models"
        if base.endswith("/v1"):
            return base + "/models"
        return base + "/v1/models"
    if provider == "anthropic":
        if base.endswith("/v1"):
            return base + "/models"
        return base + "/v1/models"
    return base + "/models"


def _headers(provider: str, key: str) -> Dict[str, str]:
    if provider == "anthropic":
        return {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "User-Agent": "sistema-agentes-local/0.1",
        }
    headers = {
        "Authorization": f"Bearer {key}",
        "User-Agent": "sistema-agentes-local/0.1",
    }
    return headers


def _ollama_models() -> List[Dict[str, Any]]:
    try:
        response = requests.get(
            f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=3
        )
        response.raise_for_status()
        data = response.json()
        items = data.get("models", []) if isinstance(data, dict) else []
    except Exception:
        items = []

    models: List[Dict[str, Any]] = []
    for item in items:
        name = str(item.get("name") or "").strip()
        if not name or not _is_catalog_model(name):
            continue
        models.append(
            {
                "id": f"ollama:{name}",
                "provider": "ollama",
                "model": name,
                "label": name,
                "kind": detect_model_kind(name),
                "effective_model": effective_model("ollama", name),
                "source": "local",
            }
        )
    return sorted(models, key=lambda item: item["label"])


def _provider_credentials(provider: str) -> Dict[str, Any]:
    connection = get_connection(provider)
    key = connection.get("api_key") or ""
    base_url = connection.get("base_url") or ""
    if not key:
        profiles = get_all_profiles()
        for profile in profiles.values():
            if str(profile.get("provider")) != provider:
                continue
            key = str(profile.get("api_key") or "").strip()
            base_url = base_url or str(profile.get("base_url") or "").strip()
            if key:
                break
    return {
        "provider": provider,
        "base_url": base_url,
        "api_key": key,
        "label": connection.get("label", provider),
        "requires_key": connection.get("requires_key", True),
    }


def _fetch_provider(provider: str) -> List[Dict[str, Any]]:
    creds = _provider_credentials(provider)
    if creds["requires_key"] and not creds["api_key"]:
        return []
    base_url = creds["base_url"] or PROVIDERS[provider]["base_url"]
    if not base_url:
        return []

    url = _models_url(provider, base_url)
    try:
        response = requests.get(
            url,
            headers=_headers(provider, creds["api_key"]),
            timeout=6,
        )
        response.raise_for_status()
        data = response.json()
        raw_items = data.get("data") or data.get("models") or []
    except Exception:
        raw_items = []

    models: List[Dict[str, Any]] = []
    if isinstance(raw_items, list):
        for item in raw_items:
            if isinstance(item, str):
                model_id = item
            elif isinstance(item, dict):
                model_id = item.get("id") or item.get("name")
            else:
                model_id = None
            model_id = str(model_id or "").strip()
            if not model_id or not _is_catalog_model(model_id):
                continue
            models.append(
                {
                    "id": f"{provider}:{model_id}",
                    "provider": provider,
                    "model": model_id,
                    "label": model_id,
                    "kind": detect_model_kind(model_id),
                    "effective_model": effective_model(provider, model_id),
                    "source": "api",
                }
            )

    # Fallback/merge de presets: garantiza que los modelos de imagen/vídeo
    # conocidos aparezcan aunque /models solo devuelva modelos de chat.
    existing = {item["model"] for item in models}
    for model_id in PROVIDERS[provider].get("models", []):
        if model_id in existing:
            continue
        kind = detect_model_kind(model_id)
        if models and kind == "chat":
            continue
        models.append(
            {
                "id": f"{provider}:{model_id}",
                "provider": provider,
                "model": model_id,
                "label": model_id,
                "kind": kind,
                "effective_model": effective_model(provider, model_id),
                "source": "preset",
            }
        )

    # Deduplicar por id
    unique: Dict[str, Dict[str, Any]] = {}
    for item in models:
        unique[item["id"]] = item
    return sorted(unique.values(), key=lambda item: item["label"])


def get_model_catalog(force: bool = False) -> Dict[str, Any]:
    """Devuelve slots + modelos locales + modelos de proveedores configurados."""
    now = time.time()
    if not force and _cache["result"] is not None:
        if now - _cache["ts"] < _CACHE_TTL:
            return copy.deepcopy(_cache["result"])

    profiles = get_all_profiles()
    slots: List[Dict[str, Any]] = []
    for slot in SLOTS:
        if slot == "embedding":
            continue
        profile = profiles.get(slot)
        if not profile:
            continue
        provider = str(profile.get("provider", "ollama"))
        model = str(profile.get("model", ""))
        slots.append(
            {
                "id": f"slot:{slot}",
                "slot": slot,
                "provider": provider,
                "model": model,
                "label": f"{slot} · {model}",
                "kind": detect_model_kind(model),
                "effective_model": effective_model(provider, model),
                "api_key_set": bool(profile.get("api_key")),
            }
        )

    groups: List[Dict[str, Any]] = []

    local_models = _ollama_models()
    if local_models:
        groups.append(
            {
                "id": "ollama",
                "label": "Ollama local",
                "models": local_models,
            }
        )

    for provider in ("opencode", "nvidia", "openai", "anthropic", "custom"):
        model_items = _fetch_provider(provider)
        if not model_items:
            continue
        groups.append(
            {
                "id": provider,
                "label": PROVIDERS[provider]["label"],
                "models": model_items,
            }
        )

    result = {
        "slots": slots,
        "providers": groups,
        "generated_at": time.time(),
    }
    _cache["ts"] = now
    _cache["result"] = result
    return copy.deepcopy(result)


def invalidate_catalog() -> None:
    _cache["ts"] = 0.0
    _cache["result"] = None
