"""Persistencia de conversaciones por agente en SQLite local.

Cada agente (`custom:slug` o `builtin:key`) tiene su propio historial,
completamente aislado de los demás. La base de datos es un archivo SQLite
local (`data/chat_memory.db` por defecto), sin servicios externos.

Los JSON antiguos de `data/chats/*.json` se migran automáticamente la primera
vez que se abre la base de datos.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ruta heredada (solo para migrar los JSON anteriores).
CHATS_DIR = Path(
    os.getenv("CHATS_DIR")
    or (Path(__file__).resolve().parents[2] / "data" / "chats")
)

CHAT_DB_PATH = Path(
    os.getenv("CHAT_DB_PATH")
    or (Path(__file__).resolve().parents[2] / "data" / "chat_memory.db")
)

MAX_MESSAGES = 200
CONTEXT_MESSAGES = 30
SUMMARY_MIN_MESSAGES = 20
SUMMARY_MIN_NEW = 16

_lock = threading.RLock()
_initialized: set[str] = set()


def _db_path() -> Path:
    return Path(CHAT_DB_PATH)


def _safe_id(agent_id: str) -> str:
    """Nombre seguro para compatibilidad con la migración JSON."""
    safe = re.sub(r"[^\w.-]+", "_", agent_id.strip())[:100]
    return safe or "agente"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_chat_messages_agent
            ON chat_messages(agent_id, id);

        CREATE TABLE IF NOT EXISTS chat_summaries (
            agent_id TEXT PRIMARY KEY,
            summary TEXT NOT NULL,
            covered_message_id INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chat_migrations (
            source TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL
        );
        """
    )
    conn.commit()


def _migrate_legacy(conn: sqlite3.Connection) -> None:
    if not CHATS_DIR.is_dir():
        return
    for path in sorted(CHATS_DIR.glob("*.json")):
        try:
            done = conn.execute(
                "SELECT 1 FROM chat_migrations WHERE source = ?", (path.name,)
            ).fetchone()
            if done:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        messages = data.get("messages") if isinstance(data, dict) else data
        if not isinstance(messages, list):
            messages = []
        for message in messages:
            if not isinstance(message, dict):
                continue
            role = str(message.get("role") or "user")
            content = str(message.get("content") or "")
            if not content:
                continue
            meta = {
                key: value
                for key, value in message.items()
                if key not in {"role", "content", "timestamp"}
            }
            conn.execute(
                """
                INSERT INTO chat_messages
                    (agent_id, role, content, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    str(data.get("agent_id") if isinstance(data, dict) else "")
                    or path.stem.replace("_", ":", 1),
                    role,
                    content,
                    json.dumps(meta, ensure_ascii=False),
                    str(message.get("timestamp") or _now()),
                ),
            )
        conn.execute(
            "INSERT OR IGNORE INTO chat_migrations (source, applied_at) VALUES (?, ?)",
            (path.name, _now()),
        )
    conn.commit()


def _init(conn: sqlite3.Connection) -> None:
    key = str(_db_path())
    if key in _initialized:
        return
    _ensure_schema(conn)
    _migrate_legacy(conn)
    _initialized.add(key)


def _row_to_message(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        meta = json.loads(row["metadata_json"] or "{}")
    except Exception:
        meta = {}
    message: Dict[str, Any] = {
        "role": row["role"],
        "content": row["content"],
        "timestamp": row["created_at"],
    }
    if isinstance(meta, dict):
        message.update(meta)
    return message


def get_messages(agent_id: str) -> List[Dict[str, Any]]:
    """Últimos `MAX_MESSAGES` mensajes del agente, en orden cronológico."""
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            rows = conn.execute(
                """
                SELECT * FROM (
                    SELECT id, role, content, metadata_json, created_at
                    FROM chat_messages WHERE agent_id = ?
                    ORDER BY id DESC LIMIT ?
                ) ORDER BY id ASC
                """,
                (agent_id, MAX_MESSAGES),
            ).fetchall()
            return [_row_to_message(row) for row in rows]
        finally:
            conn.close()


def get_recent_messages(agent_id: str, limit: int = CONTEXT_MESSAGES) -> List[Dict[str, Any]]:
    """Mensajes recientes para el contexto del modelo."""
    limit = max(1, int(limit))
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            rows = conn.execute(
                """
                SELECT * FROM (
                    SELECT id, role, content, metadata_json, created_at
                    FROM chat_messages WHERE agent_id = ?
                    ORDER BY id DESC LIMIT ?
                ) ORDER BY id ASC
                """,
                (agent_id, limit),
            ).fetchall()
            return [_row_to_message(row) for row in rows]
        finally:
            conn.close()


def append_message(
    agent_id: str,
    role: str,
    content: str,
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Añade un mensaje al historial aislado del agente."""
    created_at = _now()
    metadata = dict(meta or {})
    message: Dict[str, Any] = {
        "role": role,
        "content": content,
        "timestamp": created_at,
    }
    message.update(metadata)
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            conn.execute(
                """
                INSERT INTO chat_messages
                    (agent_id, role, content, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    agent_id,
                    role,
                    content,
                    json.dumps(metadata, ensure_ascii=False),
                    created_at,
                ),
            )
            conn.commit()
            return message
        finally:
            conn.close()


def delete_messages_after(agent_id: str, message_id: int) -> int:
    """Elimina mensajes posteriores a `message_id` (p. ej. una llamada fallida)."""
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            deleted = conn.execute(
                "DELETE FROM chat_messages WHERE agent_id = ? AND id > ?",
                (agent_id, int(message_id)),
            ).rowcount
            conn.commit()
            return deleted
        finally:
            conn.close()


def clear_messages(agent_id: str) -> bool:
    """Borra el historial y el resumen del agente."""
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            deleted = conn.execute(
                "DELETE FROM chat_messages WHERE agent_id = ?", (agent_id,)
            ).rowcount
            conn.execute("DELETE FROM chat_summaries WHERE agent_id = ?", (agent_id,))
            conn.commit()
            return deleted > 0
        finally:
            conn.close()


def count_messages(agent_id: str) -> int:
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            row = conn.execute(
                "SELECT COUNT(*) AS total FROM chat_messages WHERE agent_id = ?",
                (agent_id,),
            ).fetchone()
            return int(row["total"] if row else 0)
        finally:
            conn.close()


def get_summary(agent_id: str) -> Optional[str]:
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            row = conn.execute(
                "SELECT summary FROM chat_summaries WHERE agent_id = ?",
                (agent_id,),
            ).fetchone()
            if row and str(row["summary"] or "").strip():
                return str(row["summary"]).strip()
            return None
        finally:
            conn.close()


def get_last_message_id(agent_id: str) -> int:
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            row = conn.execute(
                "SELECT MAX(id) AS last_id FROM chat_messages WHERE agent_id = ?",
                (agent_id,),
            ).fetchone()
            return int(row["last_id"] or 0) if row else 0
        finally:
            conn.close()


def set_summary(agent_id: str, summary: str, covered_message_id: int) -> None:
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            conn.execute(
                """
                INSERT INTO chat_summaries
                    (agent_id, summary, covered_message_id, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(agent_id) DO UPDATE SET
                    summary = excluded.summary,
                    covered_message_id = excluded.covered_message_id,
                    updated_at = excluded.updated_at
                """,
                (agent_id, summary.strip(), int(covered_message_id), _now()),
            )
            conn.commit()
        finally:
            conn.close()


def needs_summary(agent_id: str) -> bool:
    """True cuando hay suficientes mensajes nuevos desde el último resumen."""
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            row = conn.execute(
                """
                SELECT COUNT(*) AS total, MAX(id) AS last_id
                FROM chat_messages WHERE agent_id = ?
                """,
                (agent_id,),
            ).fetchone()
            total = int(row["total"] or 0) if row else 0
            last_id = int(row["last_id"] or 0) if row else 0
            summary_row = conn.execute(
                "SELECT covered_message_id FROM chat_summaries WHERE agent_id = ?",
                (agent_id,),
            ).fetchone()
            covered = int(summary_row["covered_message_id"] or 0) if summary_row else 0
            return total >= SUMMARY_MIN_MESSAGES and (last_id - covered) >= SUMMARY_MIN_NEW
        finally:
            conn.close()


def get_transcript(agent_id: str, limit: int = 80) -> List[Dict[str, Any]]:
    """Mensajes con id para construir resúmenes y exportaciones."""
    with _lock:
        conn = _connect()
        try:
            _init(conn)
            rows = conn.execute(
                """
                SELECT * FROM (
                    SELECT id, role, content, metadata_json, created_at
                    FROM chat_messages WHERE agent_id = ?
                    ORDER BY id DESC LIMIT ?
                ) ORDER BY id ASC
                """,
                (agent_id, max(1, int(limit))),
            ).fetchall()
            result = []
            for row in rows:
                message = _row_to_message(row)
                message["id"] = int(row["id"])
                result.append(message)
            return result
        finally:
            conn.close()
