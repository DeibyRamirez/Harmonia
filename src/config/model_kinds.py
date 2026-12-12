"""Detección de la modalidad de un modelo a partir de su identificador.

No pretende ser perfecto: los proveedores no publican una taxonomía uniforme.
Se usa para enrutar el chat a un adaptador de texto, imagen o vídeo y para
mostrar badges en el catálogo. El usuario puede corregir el endpoint en la
conexión si un modelo concreto no sigue la convención.
"""
from __future__ import annotations

from typing import Literal

ModelKind = Literal["chat", "image", "video", "audio", "embedding"]

_VIDEO_TOKENS = (
    "sora",
    "veo",
    "kling",
    "runway",
    "luma",
    "pika",
    "video",
    "gen-3",
    "gen-4",
)
_IMAGE_TOKENS = (
    "dall-e",
    "gpt-image",
    "image",
    "imagen",
    "flux",
    "stable-diffusion",
    "sdxl",
    "midjourney",
    "ideogram",
    "kandinsky",
    "recraft",
    "photon",
)
_AUDIO_TOKENS = ("whisper", "tts", "audio", "speech", "musicgen")
_EMBED_TOKENS = ("embed", "embedding", "bge-", "e5-")


def detect_model_kind(model_id: str) -> ModelKind:
    value = str(model_id or "").lower()
    if any(token in value for token in _VIDEO_TOKENS):
        return "video"
    if any(token in value for token in _IMAGE_TOKENS):
        return "image"
    if any(token in value for token in _AUDIO_TOKENS):
        return "audio"
    if any(token in value for token in _EMBED_TOKENS):
        return "embedding"
    return "chat"


def is_media_kind(kind: str) -> bool:
    return kind in ("image", "video", "audio")
