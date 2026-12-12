"""Configuración runtime de proveedores LLM (Ollama local + cloud).

Cada "slot" (`fast`, `reasoning`, `code`, `embedding`) apunta a un proveedor y
modelo. La configuración se guarda en `data/llm_config.json` (ignorado por git)
y las claves pueden venir de ese archivo o de variables de entorno.

Proveedores soportados:
- Ollama (local, sin API key)
- OpenAI
- Anthropic
- NVIDIA NIM (endpoint compatible con OpenAI)
- OpenCode Go / custom (cualquier endpoint compatible con OpenAI)
"""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config.settings import settings

# El ejecutable de escritorio define estas rutas junto al .exe.
CONFIG_PATH = Path(
    os.getenv("LLM_CONFIG_PATH")
    or (Path(__file__).resolve().parents[2] / "data" / "llm_config.json")
)
CONNECTIONS_PATH = Path(
    os.getenv("LLM_CONNECTIONS_PATH")
    or (Path(__file__).resolve().parents[2] / "data" / "llm_connections.json")
)
SLOTS = ("fast", "reasoning", "code", "embedding")

_lock = threading.RLock()
_cache: Optional[Dict[str, Any]] = None
_connections_cache: Optional[Dict[str, Any]] = None

PROVIDERS: Dict[str, Dict[str, Any]] = {
    "ollama": {
        "label": "Ollama (local)",
        "base_url": settings.ollama_base_url,
        "requires_key": False,
        "help": "Modelos locales. No requiere API key. Ejemplo: llama3.2:3b",
        "models": ["llama3.2:3b", "llama3:latest", "qwen2.5:7b", "codellama:7b"],
        "env": None,
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "requires_key": True,
        "help": "API key de OpenAI. Ejemplo: gpt-4o-mini / dall-e-3",
        "models": [
            "gpt-4o-mini",
            "gpt-4o",
            "gpt-4.1-mini",
            "o4-mini",
            "dall-e-3",
            "gpt-image-1",
            "sora",
        ],
        "image_endpoint": "/images/generations",
        "video_endpoint": "/videos",
        "env": "OPENAI_API_KEY",
    },
    "anthropic": {
        "label": "Anthropic (Claude)",
        "base_url": "https://api.anthropic.com",
        "requires_key": True,
        "help": "API key de Anthropic. Ejemplo: claude-sonnet-4-5",
        "models": [
            "claude-sonnet-4-5",
            "claude-haiku-4-5",
            "claude-3-7-sonnet-latest",
            "claude-3-5-haiku-latest",
        ],
        "env": "ANTHROPIC_API_KEY",
    },
    "nvidia": {
        "label": "NVIDIA NIM",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "requires_key": True,
        "help": "API key de build.nvidia.com. Endpoint OpenAI-compatible.",
        "models": [
            "meta/llama-3.3-70b-instruct",
            "nvidia/llama-3.3-nemotron-super-49b-v1.5",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "deepseek-ai/deepseek-v4-flash",
        ],
        "image_endpoint": "/images/generations",
        "video_endpoint": "/videos",
        "env": "NVIDIA_API_KEY",
    },
    "opencode": {
        "label": "OpenCode Go / compatible",
        "base_url": "https://opencode.ai/inference/go/openai/v1",
        "requires_key": True,
        "help": (
            "Go: https://opencode.ai/inference/go/openai/v1 · "
            "Pay-as-you-go: https://opencode.ai/inference/openai/v1. "
            "El sistema envía x-opencode-session automáticamente."
        ),
        "models": ["kimi-k3", "deepseek-v4.1-flash", "glm-5.3", "qwen3.8-max"],
        "image_endpoint": "/images/generations",
        "video_endpoint": "/videos",
        "env": "OPENCODE_API_KEY",
    },
    "custom": {
        "label": "Custom (OpenAI-compatible)",
        "base_url": "",
        "requires_key": True,
        "help": "Cualquier endpoint compatible con OpenAI (LM Studio, vLLM, etc.).",
        "models": [],
        "image_endpoint": "/images/generations",
        "video_endpoint": "/videos",
        "env": "CUSTOM_LLM_API_KEY",
    },
}

MODEL_PREFIXES = {
    "ollama": "ollama/",
    "openai": "openai/",
    "anthropic": "anthropic/",
    "nvidia": "openai/",
    "opencode": "openai/",
    "custom": "openai/",
}


# ============================================
# Defaults
# ============================================
def _bare_model(model: str) -> str:
    """Quita el prefijo de proveedor de LiteLLM ('ollama/llama3.2:3b')."""
    value = str(model or "").strip()
    for prefix in ("ollama/", "openai/", "anthropic/", "nvidia_nim/"):
        if value.startswith(prefix):
            return value[len(prefix):]
    return value


def _default_profiles() -> Dict[str, Dict[str, Any]]:
    return {
        "fast": {
            "provider": "ollama",
            "model": _bare_model(settings.ollama_fast_model),
            "base_url": settings.ollama_base_url,
            "api_key": "",
            "temperature": 0.1,
            "max_tokens": 2048,
            "timeout": settings.ollama_timeout_fast,
        },
        "reasoning": {
            "provider": "ollama",
            "model": _bare_model(settings.ollama_reasoning_model),
            "base_url": settings.ollama_base_url,
            "api_key": "",
            "temperature": 0.3,
            "max_tokens": 4096,
            "timeout": settings.ollama_timeout_reasoning,
        },
        "code": {
            "provider": "ollama",
            "model": _bare_model(settings.ollama_code_model),
            "base_url": settings.ollama_base_url,
            "api_key": "",
            "temperature": 0.2,
            "max_tokens": 8192,
            "timeout": settings.ollama_timeout_code,
        },
        "embedding": {
            "provider": "ollama",
            "model": _bare_model(settings.ollama_embedding_model),
            "base_url": settings.ollama_base_url,
            "api_key": "",
            "temperature": 0.0,
            "max_tokens": 8192,
            "timeout": settings.ollama_timeout_fast,
        },
    }


def _merge(raw: Optional[Dict[str, Any]], apply_env: bool = True) -> Dict[str, Any]:
    profiles = _default_profiles()
    if isinstance(raw, dict):
        saved = raw.get("profiles", raw)
        if isinstance(saved, dict):
            for slot, values in saved.items():
                if slot in profiles and isinstance(values, dict):
                    profiles[slot].update(values)
    # Fallback de API keys desde conexiones, entorno o .env
    if apply_env:
        for slot, profile in profiles.items():
            provider = str(profile.get("provider", "ollama"))
            if not profile.get("api_key"):
                profile["api_key"] = provider_connection_key(provider)
    return profiles


def provider_env_key(provider: str) -> str:
    """Clave del proveedor desde variable de proceso o `.env` (Settings)."""
    env_name = PROVIDERS.get(provider, {}).get("env")
    if not env_name:
        return ""
    value = os.getenv(env_name) or getattr(settings, env_name.lower(), "") or ""
    return str(value).strip()


# ============================================
# Conexiones API por proveedor
# ============================================
def _default_connections() -> Dict[str, Dict[str, Any]]:
    return {
        provider: {
            "base_url": preset["base_url"],
            "api_key": "",
            "image_endpoint": preset.get("image_endpoint", ""),
            "video_endpoint": preset.get("video_endpoint", ""),
        }
        for provider, preset in PROVIDERS.items()
        if preset.get("requires_key")
    }


def _read_connections_file() -> Dict[str, Any]:
    try:
        if CONNECTIONS_PATH.is_file():
            data = json.loads(CONNECTIONS_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data.get("connections", data)
    except Exception:
        pass
    return {}


def _connections_raw(force: bool = False) -> Dict[str, Dict[str, Any]]:
    global _connections_cache
    with _lock:
        if _connections_cache is None or force:
            connections = _default_connections()
            incoming = _read_connections_file()
            for provider, values in incoming.items():
                if provider in connections and isinstance(values, dict):
                    connections[provider].update(values)
            _connections_cache = connections
        return copy.deepcopy(_connections_cache)


def provider_connection_key(provider: str) -> str:
    """Key de la conexión guardada; si no hay, cae a `.env`/entorno."""
    if provider not in PROVIDERS or not PROVIDERS[provider].get("requires_key"):
        return ""
    connection = _connections_raw().get(provider, {})
    key = str(connection.get("api_key") or "").strip()
    return key or provider_env_key(provider)


def get_connection(provider: str) -> Dict[str, Any]:
    """Conexión efectiva (interna) con base URL y key resueltas."""
    if provider not in PROVIDERS:
        raise ValueError(f"Proveedor inválido: {provider}")
    preset = PROVIDERS[provider]
    connection = _connections_raw().get(provider, {})
    base_url = str(connection.get("base_url") or preset["base_url"] or "").rstrip("/")
    api_key = provider_connection_key(provider)
    return {
        "provider": provider,
        "label": preset["label"],
        "base_url": base_url,
        "api_key": api_key,
        "requires_key": bool(preset.get("requires_key")),
        "env": preset.get("env"),
        "image_endpoint": str(
            connection.get("image_endpoint")
            or preset.get("image_endpoint")
            or ""
        ),
        "video_endpoint": str(
            connection.get("video_endpoint")
            or preset.get("video_endpoint")
            or ""
        ),
    }


def sanitize_connection(provider: str) -> Dict[str, Any]:
    connection = get_connection(provider)
    return {
        "provider": provider,
        "label": connection["label"],
        "base_url": connection["base_url"],
        "requires_key": connection["requires_key"],
        "api_key_set": bool(connection["api_key"]),
        "api_key_hint": _mask_key(connection["api_key"]),
        "image_endpoint": connection.get("image_endpoint", ""),
        "video_endpoint": connection.get("video_endpoint", ""),
    }


def save_connections(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Guarda keys/base URL por proveedor y recarga los perfiles."""
    global _connections_cache
    if not isinstance(payload, dict):
        raise ValueError("Formato inválido: se esperaba {connections: {...}}")

    connections = _connections_raw(force=True)
    with _lock:
        for provider, values in payload.items():
            if provider not in connections or not isinstance(values, dict):
                continue
            current = connections[provider]
            preset = PROVIDERS[provider]

            if "base_url" in values:
                base_url = str(values.get("base_url") or "").strip()
            else:
                base_url = str(current.get("base_url") or "").strip()
            if not base_url:
                base_url = preset["base_url"]
            current["base_url"] = base_url.rstrip("/") if base_url else ""

            if "image_endpoint" in values:
                current["image_endpoint"] = str(
                    values.get("image_endpoint") or ""
                ).strip()
            if "video_endpoint" in values:
                current["video_endpoint"] = str(
                    values.get("video_endpoint") or ""
                ).strip()

            if values.get("clear_key"):
                current["api_key"] = ""
            elif values.get("api_key"):
                current["api_key"] = str(values["api_key"]).strip()

        CONNECTIONS_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONNECTIONS_PATH.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"version": 1, "connections": connections}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(CONNECTIONS_PATH)
        _connections_cache = connections

    # Reaplicar keys de conexión a los perfiles
    reload_config()
    return get_public_config()


def _read_file() -> Optional[Dict[str, Any]]:
    try:
        if CONFIG_PATH.is_file():
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return None
    return None


def reload_config() -> Dict[str, Any]:
    """Fuerza recarga desde disco."""
    global _cache
    with _lock:
        _cache = _merge(_read_file())
    return copy.deepcopy(_cache)


def get_all_profiles(force: bool = False) -> Dict[str, Dict[str, Any]]:
    global _cache
    with _lock:
        if _cache is None or force:
            _cache = _merge(_read_file())
        return copy.deepcopy(_cache)


def get_profile(slot: str) -> Dict[str, Any]:
    profiles = get_all_profiles()
    if slot not in profiles:
        raise ValueError(f"Slot LLM inválido: {slot}. Disponibles: {list(profiles)}")
    return profiles[slot]


# ============================================
# Model string / sanitización
# ============================================
def effective_model(provider: str, model: str) -> str:
    """Construye el identificador que entiende LiteLLM/CrewAI."""
    provider = provider if provider in MODEL_PREFIXES else "custom"
    prefix = MODEL_PREFIXES[provider]
    value = str(model or "").strip()

    if provider == "ollama":
        if value.startswith("ollama/"):
            return value
        return f"ollama/{value}"

    if provider == "anthropic":
        if value.startswith("anthropic/"):
            return value
        return f"anthropic/{value}"

    # OpenAI-compatible (openai / nvidia / opencode / custom)
    if value.startswith(("openai/", "nvidia_nim/")):
        return value
    return f"{prefix}{value}"


def _mask_key(key: str) -> Optional[str]:
    if not key:
        return None
    return f"…{key[-4:]}" if len(key) > 4 else "…"


def sanitize_profile(slot: str, profile: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "slot": slot,
        "provider": profile.get("provider", "ollama"),
        "model": profile.get("model", ""),
        "effective_model": effective_model(
            str(profile.get("provider", "ollama")), str(profile.get("model", ""))
        ),
        "base_url": profile.get("base_url", ""),
        "temperature": profile.get("temperature", 0.3),
        "max_tokens": profile.get("max_tokens", 4096),
        "timeout": profile.get("timeout", 120),
        "api_key_set": bool(profile.get("api_key")),
        "api_key_hint": _mask_key(str(profile.get("api_key") or "")),
    }


def get_public_config() -> Dict[str, Any]:
    profiles = get_all_profiles()
    return {
        "profiles": {
            slot: sanitize_profile(slot, profile) for slot, profile in profiles.items()
        },
        "connections": {
            provider: sanitize_connection(provider)
            for provider, preset in PROVIDERS.items()
            if preset.get("requires_key")
        },
        "providers": [
            {
                "id": key,
                "label": preset["label"],
                "base_url": preset["base_url"],
                "requires_key": preset["requires_key"],
                "help": preset["help"],
                "models": preset["models"],
                "image_endpoint": preset.get("image_endpoint", ""),
                "video_endpoint": preset.get("video_endpoint", ""),
            }
            for key, preset in PROVIDERS.items()
        ],
        "config_path": str(CONFIG_PATH),
        "connections_path": str(CONNECTIONS_PATH),
    }


# ============================================
# Guardar / resetear
# ============================================
def _clean_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def _clean_float(value: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def save_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Actualiza perfiles de forma parcial. Claves en claro solo en disco."""
    global _cache
    profiles = _merge(_read_file(), apply_env=False)
    incoming = payload.get("profiles", payload) if isinstance(payload, dict) else {}

    if not isinstance(incoming, dict):
        raise ValueError("Formato inválido: se esperaba {profiles: {...}}")

    with _lock:
        for slot, values in incoming.items():
            if slot not in profiles or not isinstance(values, dict):
                continue
            current = profiles[slot]

            provider = str(values.get("provider", current.get("provider", "ollama")))
            if provider not in PROVIDERS:
                raise ValueError(f"Proveedor inválido: {provider}")
            provider_changed = provider != current.get("provider")
            current["provider"] = provider

            model = str(values.get("model", current.get("model", ""))).strip()
            if not model:
                raise ValueError(f"El modelo de '{slot}' no puede estar vacío")
            current["model"] = model

            if "base_url" in values:
                base_url = str(values.get("base_url") or "").strip()
            elif provider_changed:
                base_url = ""
            else:
                base_url = str(current.get("base_url", "")).strip()
            if not base_url:
                base_url = PROVIDERS[provider]["base_url"]
            current["base_url"] = base_url.rstrip("/") if base_url else ""

            if values.get("clear_key"):
                current["api_key"] = ""
            elif values.get("api_key"):
                current["api_key"] = str(values["api_key"]).strip()
            elif provider_changed:
                # No arrastrar la clave del proveedor anterior
                current["api_key"] = ""

            current["temperature"] = _clean_float(
                values.get("temperature", current.get("temperature", 0.3)),
                float(current.get("temperature", 0.3)),
                0.0,
                1.5,
            )
            current["max_tokens"] = _clean_int(
                values.get("max_tokens", current.get("max_tokens", 4096)),
                int(current.get("max_tokens", 4096)),
                64,
                32000,
            )
            current["timeout"] = _clean_int(
                values.get("timeout", current.get("timeout", 120)),
                int(current.get("timeout", 120)),
                10,
                1800,
            )

        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG_PATH.with_suffix(".tmp")
        tmp.write_text(
            json.dumps({"version": 1, "profiles": profiles}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(CONFIG_PATH)
        _cache = _merge(profiles, apply_env=True)

    return get_public_config()


def reset_config() -> Dict[str, Any]:
    """Restaura los valores locales por defecto (borra claves guardadas)."""
    global _cache, _connections_cache
    with _lock:
        if CONFIG_PATH.is_file():
            CONFIG_PATH.unlink()
        if CONNECTIONS_PATH.is_file():
            CONNECTIONS_PATH.unlink()
        _connections_cache = None
        _cache = _merge(None)
    return get_public_config()
