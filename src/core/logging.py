"""Logging estructurado - Loguru con JSON opcional y correlation_id.

Principios:
- Single Responsibility: Solo configura logging global
- Sin acoplamiento: Los módulos siguen usando `from loguru import logger`
- correlation_id: ContextVar que viaja por todo el flujo (crew ejecución)

Uso:
    from src.core.logging import setup_logging
    setup_logging()  # una vez al arrancar CLI/API

    from src.core.logging import correlation_scope
    with correlation_scope(self.crew_id):
        ...  # todos los logs llevan correlation_id del crew
"""
from __future__ import annotations

import sys
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator, Optional

from loguru import logger

from src.config.settings import settings


_correlation_id: ContextVar[Optional[str]] = ContextVar("correlation_id", default=None)
_configured = False


# ============================================
# Correlation ID
# ============================================
def set_correlation_id(value: str) -> object:
    """Asigna correlation_id al contexto actual. Retorna token para reset."""
    return _correlation_id.set(value)


def reset_correlation_id(token: object) -> None:
    _correlation_id.reset(token)  # type: ignore[arg-type]


def get_correlation_id() -> Optional[str]:
    return _correlation_id.get()


@contextmanager
def correlation_scope(value: str) -> Iterator[None]:
    """Context manager: todos los logs del bloque llevan correlation_id."""
    token = _correlation_id.set(value)
    try:
        yield
    finally:
        _correlation_id.reset(token)


# ============================================
# Setup
# ============================================
_TEXT_FORMAT = (
    "<green>{time:HH:mm:ss}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan> | "
    "<magenta>{extra[correlation_id]}</magenta> | "
    "<level>{message}</level>"
)

_JSON_FORMAT = "{message}"


def _patch(record) -> None:
    """Inyecta correlation_id en cada record (aunque nadie haga logger.bind)."""
    record["extra"].setdefault("correlation_id", _correlation_id.get() or "-")


def setup_logging(force: bool = False) -> None:
    """Configura los sinks globales de loguru según settings.

    - LOG_FORMAT=json  -> una línea JSON por log (ingestión/ELK/Loki)
    - LOG_FORMAT=text  -> formato legible para CLI

    IMPORTANTE (robustez):
    - Siempre escribe a archivo rotativo (`logs/sistema_agentes_YYYYMMDD.log`).
    - El sink de consola (stderr) se añade SOLO si stderr es un TTY.
      Si la salida está redirigida a archivo/pipe (API en background, CI),
      escribir a stderr puede bloquear el event loop cuando el pipe se llena
      (loguru serializa con lock global) -> la API deja de responder.
    """
    global _configured
    if _configured and not force:
        return

    logger.remove()
    logger.configure(patcher=_patch)

    common = dict(
        level=settings.log_level,
        backtrace=False,
        diagnose=False,
        enqueue=False,
    )

    logs_dir = settings.logs_dir
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / "sistema_agentes_{time:YYYYMMDD}.log"

    if settings.log_format == "json":
        logger.add(
            log_file,
            serialize=True,
            format=_JSON_FORMAT,
            rotation="10 MB",
            retention=7,
            colorize=False,
            **common,
        )
    else:
        logger.add(
            log_file,
            format=_TEXT_FORMAT,
            rotation="10 MB",
            retention=7,
            colorize=False,
            **common,
        )

    # Consola solo en TTY (evita bloqueos por pipes redirigidos).
    # En builds de escritorio --noconsole, sys.stderr puede ser None.
    stderr = sys.stderr
    if stderr is not None and getattr(stderr, "isatty", lambda: False)():
        if settings.log_format == "json":
            logger.add(
                stderr,
                serialize=True,
                format=_JSON_FORMAT,
                **common,
            )
        else:
            logger.add(
                stderr,
                format=_TEXT_FORMAT,
                colorize=True,
                **common,
            )

    _configured = True
    logger.debug(f"Logging configurado (format={settings.log_format}, file={log_file})")
