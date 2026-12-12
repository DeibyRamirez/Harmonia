"""Adaptadores de generación de imagen y vídeo.

Soporta el contrato OpenAI-compatible más habitual:
- Imágenes: POST {base}/images/generations -> data[].url | data[].b64_json
- Vídeo: POST {base}/videos (o endpoint configurado) -> url directa o job
  con id/status para polling.

La media se guarda localmente en `data/media` antes de devolverla a la UI.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import httpx
from loguru import logger

from src.config.llm_providers import get_connection
from src.config.llms import LLMConfig
from src.config.model_kinds import detect_model_kind, is_media_kind
from src.generation.media_store import materialize_blocks, save_bytes


class MediaGenerationError(Exception):
    """Error de generación o de respuesta del proveedor."""


def _url(base: str, endpoint: str) -> str:
    path = (endpoint or "").strip()
    if not path:
        raise MediaGenerationError("El proveedor no tiene endpoint de media configurado")
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return f"{base.rstrip('/')}/{path.lstrip('/')}"


def _headers(provider: str, key: str) -> Dict[str, str]:
    headers = {
        "Accept": "application/json",
        "User-Agent": "sistema-agentes-local/0.1",
    }
    if key:
        headers["Authorization"] = f"Bearer {key}"
    extra = LLMConfig.get_provider_headers(provider)
    if extra:
        headers.update(extra)
    return headers


def _selection(selection: str) -> Dict[str, Any]:
    resolved = LLMConfig.resolve_model(selection)
    provider = str(resolved["provider"])
    model = str(resolved["model"])
    kind = detect_model_kind(model)
    if not is_media_kind(kind):
        raise MediaGenerationError(
            f"El modelo '{model}' no parece de imagen/vídeo (tipo detectado: {kind})"
        )
    params = resolved.get("params", {})
    base = str(params.get("api_base") or get_connection(provider)["base_url"] or "")
    key = str(params.get("api_key") or "")
    connection = get_connection(provider)
    endpoint = (
        connection.get("image_endpoint")
        if kind == "image"
        else connection.get("video_endpoint")
    )
    return {
        "provider": provider,
        "model": model,
        "kind": kind,
        "base_url": base,
        "api_key": key,
        "endpoint": endpoint or "",
        "effective_model": resolved.get("effective_model"),
        "selection": resolved.get("selection"),
    }


def _parse_media_items(data: Any) -> List[Dict[str, str]]:
    items: List[Dict[str, str]] = []
    if isinstance(data, str) and data.strip():
        value = data.strip()
        return [
            {
                "url": value if value.startswith(("http://", "https://", "data:")) else "",
                "b64": "" if value.startswith(("http://", "https://", "data:")) else value,
            }
        ]
    if isinstance(data, list):
        for item in data:
            items.extend(_parse_media_items(item))
        return items
    if not isinstance(data, dict):
        return items

    for key in ("url", "video_url", "image_url", "output_url"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            items.append({"url": value.strip(), "b64": ""})
    for key in ("b64_json", "base64", "image_base64", "video_base64"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            items.append({"url": "", "b64": value.strip()})
    for key in ("data", "images", "videos", "output", "result"):
        if key in data:
            items.extend(_parse_media_items(data[key]))
    return items


def _media_blocks(
    items: List[Dict[str, str]], kind: str, mime_default: str
) -> List[Dict[str, Any]]:
    blocks: List[Dict[str, Any]] = []
    for item in items:
        if item.get("url"):
            blocks.append(
                {
                    "type": kind,
                    "url": item["url"],
                    "mime": mime_default,
                    "alt": "Imagen generada" if kind == "image" else "Vídeo generado",
                }
            )
        elif item.get("b64"):
            blocks.append(
                {
                    "type": kind,
                    "url": f"data:{mime_default};base64,{item['b64']}",
                    "mime": mime_default,
                    "alt": "Imagen generada" if kind == "image" else "Vídeo generado",
                }
            )
    return blocks


def _request_json(
    method: str,
    url: str,
    headers: Dict[str, str],
    payload: Optional[Dict[str, Any]],
    timeout: int,
) -> Any:
    try:
        response = httpx.request(
            method,
            url,
            headers=headers,
            json=payload,
            timeout=timeout,
            follow_redirects=True,
        )
    except httpx.HTTPError as exc:
        raise MediaGenerationError(f"No se pudo conectar a {url}: {exc}") from exc

    if response.status_code >= 400:
        raise MediaGenerationError(
            f"HTTP {response.status_code} de {url}: {response.text[:1200]}"
        )
    content_type = response.headers.get("content-type", "")
    if "application/json" in content_type:
        try:
            return response.json()
        except ValueError as exc:
            raise MediaGenerationError("Respuesta JSON inválida del proveedor") from exc
    if content_type.startswith("image/") or content_type.startswith("video/"):
        saved = save_bytes(
            response.content,
            mime=content_type,
            ext=".png" if content_type.startswith("image/") else ".mp4",
        )
        return {"url": saved["url"], "mime": content_type}
    try:
        return response.json()
    except ValueError:
        raise MediaGenerationError(
            f"Respuesta no JSON del proveedor: {response.text[:500]}"
        )


def _generate_image(
    config: Dict[str, Any],
    prompt: str,
    size: str,
    count: int,
    timeout: int,
) -> Dict[str, Any]:
    url = _url(config["base_url"], config["endpoint"])
    headers = _headers(config["provider"], config["api_key"])
    payload = {
        "model": config["model"],
        "prompt": prompt,
        "n": max(1, min(int(count or 1), 4)),
        "size": size or "1024x1024",
    }
    started = time.time()
    data = _request_json("POST", url, headers, payload, timeout)
    items = _parse_media_items(data)
    if not items:
        raise MediaGenerationError(
            "El proveedor no devolvió imágenes. Respuesta: "
            f"{str(data)[:800]}"
        )
    blocks = _media_blocks(items, "image", "image/png")
    blocks = materialize_blocks(blocks)
    return {
        "content_blocks": [
            {"type": "text", "text": f"Imagen generada con {config['model']}."},
            *blocks,
        ],
        "reply": f"Imagen generada con {config['model']}.",
        "modality": "image",
        "model": config["effective_model"] or config["model"],
        "provider": config["provider"],
        "duration_seconds": round(time.time() - started, 1),
    }


def _extract_video_state(data: Any, base_url: str) -> Dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    state = {
        "status": str(data.get("status") or data.get("state") or "").lower(),
        "id": str(data.get("id") or data.get("job_id") or ""),
        "status_url": str(
            data.get("status_url")
            or data.get("poll_url")
            or data.get("urls", {}).get("get")
            or ""
        ),
        "items": _parse_media_items(data),
    }
    if state["status_url"] and not state["status_url"].startswith("http"):
        state["status_url"] = _url(base_url, state["status_url"])
    if not state["items"] and state["id"]:
        state["status_url"] = state["status_url"] or _url(
            base_url, f"/videos/{state['id']}"
        )
    return state


def _generate_video(
    config: Dict[str, Any],
    prompt: str,
    size: str,
    duration: int,
    timeout: int,
) -> Dict[str, Any]:
    url = _url(config["base_url"], config["endpoint"])
    headers = _headers(config["provider"], config["api_key"])
    payload: Dict[str, Any] = {
        "model": config["model"],
        "prompt": prompt,
        "duration": max(1, min(int(duration or 5), 60)),
    }
    if size:
        payload["size"] = size
    started = time.time()
    data = _request_json("POST", url, headers, payload, timeout=min(timeout, 120))
    state = _extract_video_state(data, config["base_url"])

    while (
        not state.get("items")
        and state.get("status") not in ("completed", "succeeded", "failed", "error")
        and state.get("status_url")
        and time.time() - started < timeout
    ):
        time.sleep(3)
        data = _request_json("GET", state["status_url"], headers, None, timeout=30)
        state = _extract_video_state(data, config["base_url"])

    if state.get("status") in ("failed", "error"):
        raise MediaGenerationError(
            f"El proveedor falló generando el vídeo: {str(data)[:800]}"
        )
    items = state.get("items") or _parse_media_items(data)
    if not items:
        raise MediaGenerationError(
            "El proveedor no devolvió un vídeo (¿job sin terminar?). "
            f"Respuesta: {str(data)[:800]}"
        )
    blocks = materialize_blocks(_media_blocks(items, "video", "video/mp4"))
    return {
        "content_blocks": [
            {"type": "text", "text": f"Vídeo generado con {config['model']}."},
            *blocks,
        ],
        "reply": f"Vídeo generado con {config['model']}.",
        "modality": "video",
        "model": config["effective_model"] or config["model"],
        "provider": config["provider"],
        "duration_seconds": round(time.time() - started, 1),
    }


def generate_media(
    selection: str,
    prompt: str,
    size: str = "1024x1024",
    count: int = 1,
    duration: int = 5,
    timeout: int = 300,
) -> Dict[str, Any]:
    """Genera imagen o vídeo y devuelve bloques listos para el chat."""
    config = _selection(selection)
    logger.info(
        "Generando {} con {} / {}",
        config["kind"],
        config["provider"],
        config["model"],
    )
    if config["kind"] == "image":
        return _generate_image(
            config, prompt, size=size, count=count, timeout=timeout
        )
    if config["kind"] == "video":
        return _generate_video(
            config, prompt, size=size, duration=duration, timeout=timeout
        )
    raise MediaGenerationError(f"Modalidad no soportada: {config['kind']}")
