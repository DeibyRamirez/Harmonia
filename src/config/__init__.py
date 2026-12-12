"""Config package - Configuración centralizada del sistema."""
from src.config.settings import settings
from src.config.llms import (
    llm_fast,
    llm_reasoning,
    llm_code,
    llm_embedding,
    LLMConfig,
)
from src.config.model_router import ModelRouter, model_router

__all__ = [
    "settings",
    "llm_fast",
    "llm_reasoning",
    "llm_code",
    "llm_embedding",
    "LLMConfig",
    "ModelRouter",
    "model_router",
]