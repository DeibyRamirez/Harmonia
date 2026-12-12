"""Almacenamiento local de imágenes, vídeos y audio generados.

Los archivos se guardan en `data/media/AAAAMM/<uuid>.<ext>` y se sirven por
`/media/...`. En el futuro ejecutable de escritorio, `MEDIA_DIR` puede apuntar
a la carpeta `media` dentro del programa.
"""
from __future__ import annotations

import base64
import binascii
import mimetypes
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable
from urllib.parse import urlparse

import httpx
from loguru import logger

from src.config.settings import settings

MAX_MEDIA_BYTES = int(os.getenv("MAX_MEDIA_MB", "200")) * 1024 * 1024


def media_root() -> Path:
    override = os.getenv("MEDIA_DIR")
    path = Path(override) if override else Path(settings.data_dir) / "media"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _extension(mime: str, fallback: str = ".bin") -> str:
    guessed = mimetypes.guess_extension((mime or "").split(";")[0].strip())
    if guessed:
        return guessed
    return fallback


def _safe_ext(ext: str) -> str:
    value = (ext or "").lower()
    if not value.startswith("."):
        value = f".{value}"
    if not re.fullmatch(r"\.[a-z0-9]{1,8}", value):
        return ".bin"
    return value


def _url_for(path: Path) -> str:
    relative = path.relative_to(media_root()).as_posix()
    return f"/media/{relative}"


def save_bytes(data: bytes, mime: str = "", ext: str = "") -> Dict[str, Any]:
    if not data:
        raise ValueError("El archivo de media está vacío")
    if len(data) > MAX_MEDIA_BYTES:
        raise ValueError(
            f"El archivo supera el límite de {MAX_MEDIA_BYTES // (1024 * 1024)} MB"
        )
    now = datetime.utcnow()
    folder = media_root() / now.strftime("%Y%m")
    folder.mkdir(parents=True, exist_ok=True)
    suffix = _safe_ext(ext) if ext else _extension(mime)
    path = folder / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(data)
    return {
        "url": _url_for(path),
        "path": str(path),
        "mime": mime or mimetypes.guess_type(path.name)[0] or "application/octet-stream",
        "size_bytes": len(data),
    }


def save_base64(value: str, mime: str = "") -> Dict[str, Any]:
    raw = value.strip()
    if raw.startswith("data:"):
        header, _, payload = raw.partition(",")
        mime = mime or header[5:].split(";")[0]
        raw = payload
    try:
        data = base64.b64decode(raw)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Base64 de media inválido") from exc
    return save_bytes(data, mime=mime, ext=_extension(mime))


def save_remote(url: str, mime: str = "", timeout: int = 120) -> Dict[str, Any]:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("La URL de media debe ser http(s)")
    with httpx.stream("GET", url, timeout=timeout, follow_redirects=True) as response:
        response.raise_for_status()
        content_type = response.headers.get("content-type", mime)
        length = response.headers.get("content-length")
        if length and int(length) > MAX_MEDIA_BYTES:
            raise ValueError(
                f"El archivo supera el límite de {MAX_MEDIA_BYTES // (1024 * 1024)} MB"
            )
        chunks = []
        total = 0
        for chunk in response.iter_bytes():
            total += len(chunk)
            if total > MAX_MEDIA_BYTES:
                raise ValueError(
                    f"El archivo supera el límite de "
                    f"{MAX_MEDIA_BYTES // (1024 * 1024)} MB"
                )
            chunks.append(chunk)
    ext = _extension(content_type)
    if ext == ".bin":
        ext = _safe_ext(Path(parsed.path).suffix or ".bin")
    return save_bytes(b"".join(chunks), mime=content_type, ext=ext)


def _materialize(block: Dict[str, Any]) -> Dict[str, Any]:
    if block.get("type") not in ("image", "video", "audio"):
        return block
    url = str(block.get("url") or "").strip()
    if not url or url.startswith("/media/"):
        return block
    try:
        if url.startswith("data:"):
            saved = save_base64(url, mime=str(block.get("mime") or ""))
        else:
            saved = save_remote(url, mime=str(block.get("mime") or ""))
        block.update(
            {
                "url": saved["url"],
                "mime": saved["mime"] or block.get("mime"),
                "size_bytes": saved["size_bytes"],
            }
        )
    except Exception as exc:
        logger.warning("No se pudo guardar la media remota {}: {}", url, exc)
        block.setdefault("remote", True)
    return block


def materialize_blocks(
    blocks: Iterable[Dict[str, Any]],
) -> list[Dict[str, Any]]:
    """Copia a local las URLs/base64 de los bloques de media."""
    return [_materialize(dict(block)) for block in blocks]
