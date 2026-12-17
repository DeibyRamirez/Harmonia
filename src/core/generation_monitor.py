"""Monitor en memoria de generaciones LLM activas.

Permite que la UI/API consulte, sin gastar tokens extra, si una generación
está avanzando (reasoning/escribiendo), cuánto lleva, cuánta actividad reciente
tiene y si quedó estancada. La generación actual se asocia mediante un
ContextVar al hilo que ejecuta la llamada LLM.
"""
from __future__ import annotations

import contextvars
import os
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional

_LOCK = threading.RLock()
_ACTIVE: Dict[str, Dict[str, Any]] = {}
_LAST: Dict[str, Dict[str, Any]] = {}
_LATEST_BY_AGENT: Dict[str, str] = {}
_CURRENT: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "harmonia_generation_id", default=None
)


def env_float(name: str, default: float, minimum: float = 0.1) -> float:
    try:
        value = float(os.getenv(name) or default)
    except (TypeError, ValueError):
        value = default
    return max(minimum, value)


def progress_warn_seconds() -> float:
    return env_float("HARMONIA_PROGRESS_WARN_SECONDS", 20.0, 1.0)


def _public(record: Dict[str, Any], *, active: bool, now: float) -> Dict[str, Any]:
    started = float(record.get("started_at") or now)
    last = float(record.get("last_activity_at") or started)
    finished = record.get("finished_at")
    elapsed = (float(finished) - started) if finished else (now - started)
    idle = (float(finished) - last) if finished else (now - last)
    idle = max(0.0, idle)
    warning = None
    if active and idle >= progress_warn_seconds():
        warning = (
            f"Sin actividad hace {int(idle)}s; si continúa sin responder se cancelará "
            "para no seguir consumiendo tokens."
        )
    return {
        "id": record.get("id"),
        "agent_id": record.get("agent_id"),
        "kind": record.get("kind"),
        "model": record.get("model"),
        "active": active,
        "status": record.get("status") or ("running" if active else "idle"),
        "attempt": int(record.get("attempt") or 1),
        "max_attempts": int(record.get("max_attempts") or 1),
        "elapsed_seconds": round(max(0.0, elapsed), 1),
        "idle_seconds": round(idle, 1),
        "chunks": int(record.get("chunks") or 0),
        "chars_received": int(record.get("chars_received") or 0),
        "reasoning_chars": int(record.get("reasoning_chars") or 0),
        "warning": warning,
        "error": record.get("error"),
    }


@contextmanager
def generation_context(
    agent_id: str, *, model: str = "", kind: str = "chat", max_attempts: int = 1
) -> Iterator[str]:
    """Registra una generación activa para `agent_id` durante el bloque."""
    now = time.time()
    gen_id = f"gen-{uuid.uuid4().hex[:12]}"
    record: Dict[str, Any] = {
        "id": gen_id,
        "agent_id": agent_id,
        "kind": kind,
        "model": model,
        "status": "starting",
        "started_at": now,
        "last_activity_at": now,
        "finished_at": None,
        "attempt": 1,
        "max_attempts": max_attempts,
        "chunks": 0,
        "chars_received": 0,
        "reasoning_chars": 0,
        "error": None,
    }
    token = _CURRENT.set(gen_id)
    with _LOCK:
        _ACTIVE[gen_id] = record
        _LATEST_BY_AGENT[agent_id] = gen_id
    try:
        yield gen_id
    finally:
        _CURRENT.reset(token)
        with _LOCK:
            rec = _ACTIVE.pop(gen_id, None)
            if rec is not None:
                rec["finished_at"] = rec.get("finished_at") or time.time()
                if rec.get("status") not in ("error", "stalled"):
                    rec["status"] = "done"
                _LAST[agent_id] = dict(rec)


def current_generation_id() -> Optional[str]:
    return _CURRENT.get()


def update_generation(**fields: Any) -> Optional[Dict[str, Any]]:
    """Actualiza la generación activa del hilo actual (sin gasto de tokens)."""
    gen_id = _CURRENT.get()
    if not gen_id:
        return None
    now = time.time()
    with _LOCK:
        rec = _ACTIVE.get(gen_id)
        if rec is None:
            return None
        if any(
            key in fields
            for key in ("chunks", "chars_received", "reasoning_chars", "chunk")
        ):
            rec["last_activity_at"] = now
        chunk_fields = fields.pop("chunk", None)
        if chunk_fields:
            rec["chunks"] = int(rec.get("chunks") or 0) + 1
            if chunk_fields.get("chars"):
                rec["chars_received"] = int(rec.get("chars_received") or 0) + int(
                    chunk_fields["chars"]
                )
            if chunk_fields.get("reasoning_chars"):
                rec["reasoning_chars"] = int(rec.get("reasoning_chars") or 0) + int(
                    chunk_fields["reasoning_chars"]
                )
            if rec.get("status") != "stalled":
                rec["status"] = (
                    "writing"
                    if int(rec.get("chars_received") or 0) > 0
                    else (
                        "reasoning"
                        if int(rec.get("reasoning_chars") or 0) > 0
                        else rec.get("status")
                    )
                )
        if rec.get("status") == "stalled" and fields.get("status") == "error":
            # No degradar el estado stalled al error final
            fields = {k: v for k, v in fields.items() if k != "status"}
        rec.update(fields)
        return dict(rec)


def mark_stalled(message: str) -> None:
    update_generation(status="stalled", error=message)


def snapshot(agent_id: str) -> Dict[str, Any]:
    """Estado de la generación activa (o última terminada) de un agente."""
    now = time.time()
    with _LOCK:
        gen_id = _LATEST_BY_AGENT.get(agent_id)
        if gen_id and gen_id in _ACTIVE:
            return _public(_ACTIVE[gen_id], active=True, now=now)
        last = _LAST.get(agent_id)
        if last:
            return _public(last, active=False, now=now)
    return {
        "id": None,
        "agent_id": agent_id,
        "kind": None,
        "model": None,
        "active": False,
        "status": "idle",
        "attempt": 1,
        "max_attempts": 1,
        "elapsed_seconds": 0.0,
        "idle_seconds": 0.0,
        "chunks": 0,
        "chars_received": 0,
        "reasoning_chars": 0,
        "warning": None,
        "error": None,
    }


def clear(agent_id: Optional[str] = None) -> None:
    """Limpia el estado en memoria (útil en pruebas)."""
    with _LOCK:
        if agent_id is None:
            _ACTIVE.clear()
            _LAST.clear()
            _LATEST_BY_AGENT.clear()
            return
        gen_id = _LATEST_BY_AGENT.pop(agent_id, None)
        if gen_id:
            _ACTIVE.pop(gen_id, None)
        _LAST.pop(agent_id, None)
