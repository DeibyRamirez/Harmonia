"""Configuración multi-proveedor de LLMs (Ollama local + cloud).

Los slots (`fast`, `reasoning`, `code`, `embedding`) se configuran en
`data/llm_config.json` mediante la UI de Configuración. Este módulo construye
instancias CrewAI/LLM y expone parámetros para LiteLLM.
"""
from __future__ import annotations

import secrets
import time
from functools import lru_cache
from typing import Any, Dict, Literal, Optional

from crewai import LLM

from src.config.llm_providers import (
    PROVIDERS,
    SLOTS,
    effective_model,
    get_all_profiles,
    get_connection,
    get_profile,
    provider_connection_key,
)
from src.config.settings import settings

ModelKey = Literal["fast", "reasoning", "code", "embedding"]

_DESCRIPTIONS = {
    "fast": "Modelo rápido - clasificación, extracción, formateo",
    "reasoning": "Modelo razonamiento - análisis, planificación, decisiones",
    "code": "Modelo código - generación, revisión, refactor",
    "embedding": "Modelo embeddings - memoria semántica, búsqueda vectorial",
}

# OpenCode Go/Console requiere una sesión estable para enrutar/cachear.
# Es estable durante la vida del proceso y se envía como cabecera.
_OPENCODE_SESSION_ID = f"ses_{secrets.token_hex(8)}"
_OPENCODE_HEADERS = {
    "x-opencode-session": _OPENCODE_SESSION_ID,
    "User-Agent": "sistema-agentes-local/0.1",
}


class LLMConfig:
    """Factory de instancias LLM - Singleton lógico via lru_cache.

    La configuración efectiva se lee de ``data/llm_config.json`` (gestionado
    por ``src.config.llm_providers``). Al guardar cambios desde la API se debe
    llamar ``LLMConfig.clear_cache()``.
    """

    @classmethod
    @lru_cache(maxsize=12)
    def get_llm(cls, model_key: ModelKey) -> LLM:
        """Retorna una instancia LLM cacheada para el slot dado."""
        if model_key not in SLOTS:
            raise ValueError(
                f"Modelo '{model_key}' no válido. Disponibles: {list(SLOTS)}"
            )

        profile = get_profile(model_key)
        provider = str(profile.get("provider", "ollama"))
        model = effective_model(provider, str(profile.get("model", "")))

        kwargs: Dict[str, Any] = {
            "model": model,
            "temperature": float(profile.get("temperature", 0.3)),
            "max_tokens": int(profile.get("max_tokens", 4096)),
            "timeout": int(profile.get("timeout", 120)),
            "request_timeout": int(profile.get("timeout", 120)),
        }
        base_url = str(profile.get("base_url") or "").strip()
        if base_url:
            kwargs["base_url"] = base_url
        api_key = str(profile.get("api_key") or "").strip()
        if api_key:
            kwargs["api_key"] = api_key
        if provider == "opencode":
            kwargs["extra_headers"] = cls.get_provider_headers(provider)

        return LLM(**kwargs)

    @classmethod
    def get_config(cls, model_key: ModelKey) -> Dict[str, Any]:
        """Retorna configuración efectiva (sin exponer la API key)."""
        if model_key not in SLOTS:
            raise ValueError(f"Modelo '{model_key}' no válido")
        profile = get_profile(model_key)
        provider = str(profile.get("provider", "ollama"))
        return {
            "provider": provider,
            "model": effective_model(provider, str(profile.get("model", ""))),
            "base_url": profile.get("base_url", ""),
            "temperature": profile.get("temperature", 0.3),
            "max_tokens": profile.get("max_tokens", 4096),
            "timeout": profile.get("timeout", 120),
            "api_key_set": bool(profile.get("api_key")),
            "description": _DESCRIPTIONS.get(model_key, ""),
        }

    @classmethod
    def get_litellm_params(cls, model_key: ModelKey) -> Dict[str, Any]:
        """Parámetros para `litellm.completion` (model/api_base/api_key)."""
        return cls.resolve_model(str(model_key))["params"]

    @classmethod
    def resolve_model(cls, selection: Optional[str]) -> Dict[str, Any]:
        """Resuelve un slot (`reasoning`) o un modelo (`opencode:kimi-k3`).

        Retorna params de LiteLLM + metadatos para la UI/bitácora.
        """
        value = str(selection or "reasoning").strip()
        slot = value[5:] if value.startswith("slot:") else value
        if slot in SLOTS:
            profile = get_profile(slot)
            provider = str(profile.get("provider", "ollama"))
            model = str(profile.get("model", ""))
            base_url = str(profile.get("base_url") or "").strip()
            api_key = str(profile.get("api_key") or "").strip()
            if not api_key:
                api_key = provider_connection_key(provider)
            params: Dict[str, Any] = {
                "model": effective_model(provider, model),
            }
            if base_url:
                params["api_base"] = base_url.rstrip("/")
            if api_key:
                params["api_key"] = api_key
            headers = cls.get_provider_headers(provider)
            if headers:
                params["extra_headers"] = headers
            return {
                "selection": f"slot:{slot}",
                "slot": slot,
                "provider": provider,
                "model": model,
                "effective_model": params["model"],
                "timeout": int(profile.get("timeout", 300)),
                "params": params,
            }

        provider, sep, model = value.partition(":")
        if not sep or provider not in PROVIDERS or not model.strip():
            raise ValueError(
                f"Modelo/selección inválida: '{value}'. Usa un slot ({', '.join(SLOTS)}) "
                "o 'provider:model' (ej. opencode:kimi-k3)."
            )

        model = model.strip()
        preset = PROVIDERS[provider]
        connection = get_connection(provider)
        base_url = str(connection.get("base_url") or preset.get("base_url") or "").strip()
        api_key = str(connection.get("api_key") or "").strip()

        # Fallback si la key/base está guardada en un slot existente
        if not api_key or not base_url:
            for profile in get_all_profiles().values():
                if str(profile.get("provider")) != provider:
                    continue
                if not api_key and profile.get("api_key"):
                    api_key = str(profile["api_key"]).strip()
                if not base_url and profile.get("base_url"):
                    base_url = str(profile["base_url"]).strip()
                if api_key and base_url:
                    break

        if preset.get("requires_key") and not api_key:
            raise ValueError(
                f"Falta la API key de '{provider}'. Configúrala en Configuración → "
                "Conexiones de proveedores."
            )

        params = {"model": effective_model(provider, model)}
        if base_url:
            params["api_base"] = base_url.rstrip("/")
        if api_key:
            params["api_key"] = api_key
        headers = cls.get_provider_headers(provider)
        if headers:
            params["extra_headers"] = headers
        return {
            "selection": f"{provider}:{model}",
            "slot": None,
            "provider": provider,
            "model": model,
            "effective_model": params["model"],
            "timeout": 300,
            "params": params,
        }

    @classmethod
    def get_profile_key(cls, model_key: ModelKey) -> Optional[str]:
        profile = get_profile(model_key)
        key = str(profile.get("api_key") or "").strip()
        return key or None

    @classmethod
    def get_provider_headers(cls, provider: str) -> Dict[str, str]:
        """Cabeceras extra requeridas por un proveedor (p. ej. OpenCode)."""
        if provider == "opencode":
            return dict(_OPENCODE_HEADERS)
        return {}

    @classmethod
    def list_models(cls) -> Dict[str, Dict[str, Any]]:
        """Lista todos los slots con su modelo/proveedor efectivo."""
        result: Dict[str, Dict[str, Any]] = {}
        for slot in SLOTS:
            config = cls.get_config(slot)  # type: ignore[arg-type]
            result[slot] = {
                "model": config["model"],
                "provider": config["provider"],
                "base_url": config["base_url"],
                "description": config["description"],
            }
        return result

    @classmethod
    def clear_cache(cls) -> None:
        """Limpia el cache LRU y el cache de health (tras cambiar config)."""
        cls.get_llm.cache_clear()
        invalidate_health_cache()


# ============================================
# Instancias de conveniencia (solo compatibilidad)
# ============================================
# Los consumidores deben preferir LLMConfig.get_llm(...) para respetar la
# configuración runtime. Estas instancias reflejan los defaults al importar.
llm_fast = LLMConfig.get_llm("fast")
llm_reasoning = LLMConfig.get_llm("reasoning")
llm_code = LLMConfig.get_llm("code")
llm_embedding = LLMConfig.get_llm("embedding")


# ============================================
# Health Check
# ============================================
_HEALTH_TTL_SECONDS = 15.0
_health_cache: Dict[str, Any] = {"ts": 0.0, "result": None}


def invalidate_health_cache() -> None:
    _health_cache["ts"] = 0.0
    _health_cache["result"] = None


def check_ollama_health(use_cache: bool = True) -> Dict[str, Any]:
    """Verifica la salud de los slots configurados.

    - Slots Ollama: consulta `GET /api/tags` y valida que el modelo exista.
    - Slots cloud: valida que haya API key configurada (sin llamar al proveedor,
      para no generar coste ni latencia en cada health check).
    - Cache TTL (15s) y una sola llamada HTTP para todos los slots Ollama.
    """
    import requests

    now = time.time()
    if use_cache and _health_cache["result"] is not None:
        if now - _health_cache["ts"] < _HEALTH_TTL_SECONDS:
            return dict(_health_cache["result"])

    profiles = get_all_profiles()
    results: Dict[str, Any] = {}

    # Una sola consulta a Ollama si hay al menos un slot local
    ollama_profiles = [
        (slot, profile)
        for slot, profile in profiles.items()
        if slot in ("fast", "reasoning", "code")
        and str(profile.get("provider", "ollama")) == "ollama"
    ]

    installed: set[str] = set()
    server_error: Optional[str] = None
    if ollama_profiles:
        base_url = str(ollama_profiles[0][1].get("base_url") or settings.ollama_base_url)
        try:
            resp = requests.get(f"{base_url}/api/tags", timeout=3)
            resp.raise_for_status()
            installed = {m.get("name", "") for m in resp.json().get("models", [])}
        except Exception as e:
            server_error = str(e)

    for model_key in ("fast", "reasoning", "code"):
        profile = profiles.get(model_key, {})
        provider = str(profile.get("provider", "ollama"))
        model = str(profile.get("model", "")).strip()

        if provider != "ollama":
            preset = PROVIDERS.get(provider, {})
            if profile.get("api_key") or not preset.get("requires_key", True):
                results[model_key] = {
                    "status": "healthy",
                    "response_preview": f"cloud configurado ({provider}/{model})",
                    "provider": provider,
                }
            else:
                results[model_key] = {
                    "status": "unhealthy",
                    "error": f"falta API key para el proveedor '{provider}'",
                    "provider": provider,
                }
            continue

        if server_error is not None:
            results[model_key] = {
                "status": "unhealthy",
                "error": server_error,
                "provider": "ollama",
            }
            continue

        bare = model
        family = bare.split(":", 1)[0]
        match = next(
            (
                name
                for name in installed
                if name == bare or name.split(":", 1)[0] == family
            ),
            None,
        )
        if match:
            results[model_key] = {
                "status": "healthy",
                "response_preview": f"model present ({match})",
                "provider": "ollama",
            }
        else:
            results[model_key] = {
                "status": "unhealthy",
                "error": f"modelo no instalado: {bare}. Ejecuta: ollama pull {bare}",
                "provider": "ollama",
            }

    _health_cache["ts"] = now
    _health_cache["result"] = dict(results)
    return results


def check_llm_health(use_cache: bool = True) -> Dict[str, Any]:
    """Alias provider-aware usado por `/health`."""
    return check_ollama_health(use_cache=use_cache)
