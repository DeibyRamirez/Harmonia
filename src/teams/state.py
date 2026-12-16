"""Persistencia del motor de equipos.

Usa un SQLite separado (data/teams.db por defecto, configurable con la
variable TEAMS_DB) para no interferir con la base de datos principal de
Harmonia. Cada operación abre su propia conexión (thread-safe).
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


def get_db_path() -> Path:
    env = os.getenv("TEAMS_DB")
    if env:
        return Path(env).expanduser().resolve()
    return (_PROJECT_ROOT / "data" / "teams.db").resolve()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_initialized_path: Optional[Path] = None


def _ensure_initialized() -> None:
    global _initialized_path
    path = get_db_path()
    if _initialized_path == path:
        return
    init_db()
    _initialized_path = path


def _conn():
    path = get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=15.0)
    con.row_factory = sqlite3.Row
    try:
        con.execute("PRAGMA busy_timeout=5000")
        con.execute("PRAGMA journal_mode=WAL")
    except sqlite3.Error:
        pass
    return con


def init_db() -> None:
    with _conn() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS team_runs (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                goal TEXT NOT NULL,
                workspace TEXT NOT NULL,
                config TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'created',
                phase TEXT,
                phase_index INTEGER NOT NULL DEFAULT 0,
                cycle INTEGER NOT NULL DEFAULT 0,
                pause_requested INTEGER NOT NULL DEFAULT 0,
                feedback TEXT,
                retry_count INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                started_at TEXT,
                updated_at TEXT,
                finished_at TEXT
            );
            CREATE TABLE IF NOT EXISTS team_tasks (
                id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL,
                phase TEXT NOT NULL,
                role TEXT NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                attempt INTEGER NOT NULL DEFAULT 0,
                input_summary TEXT,
                output_summary TEXT,
                artifact TEXT,
                error TEXT,
                metrics TEXT,
                started_at TEXT,
                updated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS team_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                topic TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_team_tasks_run ON team_tasks(run_id);
            CREATE INDEX IF NOT EXISTS ix_team_events_run ON team_events(run_id);
            """
        )
        # Migración ligera para bases existentes (columnas añadidas en mejoras)
        cols = {row[1] for row in con.execute("PRAGMA table_info(team_runs)").fetchall()}
        if "feedback" not in cols:
            con.execute("ALTER TABLE team_runs ADD COLUMN feedback TEXT")
        if "retry_count" not in cols:
            con.execute("ALTER TABLE team_runs ADD COLUMN retry_count INTEGER NOT NULL DEFAULT 0")
        con.commit()


# ============================================
# Runs
# ============================================
def create_run(name: str, goal: str, workspace: str, config: Optional[Dict[str, Any]] = None) -> str:
    _ensure_initialized()
    run_id = f"run-{uuid.uuid4().hex[:12]}"
    now = utc_now()
    with _conn() as con:
        con.execute(
            """
            INSERT INTO team_runs (id, name, goal, workspace, config, status, updated_at)
            VALUES (?, ?, ?, ?, ?, 'created', ?)
            """,
            (run_id, name, goal, workspace, json.dumps(config or {}, ensure_ascii=False), now),
        )
        con.commit()
    add_event(run_id, "run.created", {"run_id": run_id, "name": name})
    return run_id


def get_run(run_id: str) -> Optional[Dict[str, Any]]:
    _ensure_initialized()
    with _conn() as con:
        row = con.execute("SELECT * FROM team_runs WHERE id = ?", (run_id,)).fetchone()
    if not row:
        return None
    data = dict(row)
    data["config"] = json.loads(data.get("config") or "{}")
    return data


def update_run(run_id: str, **fields: Any) -> None:
    _ensure_initialized()
    allowed = {
        "status", "phase", "phase_index", "cycle", "pause_requested",
        "error", "started_at", "finished_at", "feedback", "retry_count",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return
    updates["updated_at"] = utc_now()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    with _conn() as con:
        con.execute(
            f"UPDATE team_runs SET {set_clause} WHERE id = ?",
            (*updates.values(), run_id),
        )
        con.commit()


def reset_run_for_retry(run_id: str, from_phase: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Prepara un run failed/paused para reintentarlo desde la fase fallida.

    Conserva workspace, documentos y tareas; limpia error/cierre y reinicia el
    contador de ciclos para permitir nuevas correcciones.
    """
    _ensure_initialized()
    run = get_run(run_id)
    if not run:
        return None
    if run.get("status") not in ("failed", "paused"):
        raise ValueError(f"Solo se puede reintentar un run fallido o pausado ({run.get('status')})")
    fields: Dict[str, Any] = {
        "status": "created",
        "error": None,
        "finished_at": None,
        "pause_requested": 0,
        "cycle": 0,
        "retry_count": int(run.get("retry_count") or 0) + 1,
    }
    if from_phase:
        from src.teams.roles import PHASES, phase_index  # import local para evitar ciclos

        idx = phase_index(from_phase)
        fields["phase_index"] = idx
        fields["phase"] = PHASES[idx]["phase"]
    update_run(run_id, **fields)
    add_event(run_id, "run.retry", {"run_id": run_id, "from_phase": (get_run(run_id) or {}).get("phase")})
    return get_run(run_id)


def list_runs(limit: int = 50) -> List[Dict[str, Any]]:
    _ensure_initialized()
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM team_runs ORDER BY updated_at DESC LIMIT ?", (limit,)
        ).fetchall()
    out = []
    for row in rows:
        data = dict(row)
        data["config"] = json.loads(data.get("config") or "{}")
        out.append(data)
    return out


# ============================================
# Tasks
# ============================================
def create_task(
    run_id: str,
    phase: str,
    role: str,
    name: str,
    input_summary: str = "",
) -> str:
    _ensure_initialized()
    task_id = f"task-{uuid.uuid4().hex[:12]}"
    now = utc_now()
    with _conn() as con:
        con.execute(
            """
            INSERT INTO team_tasks
                (id, run_id, phase, role, name, status, attempt, input_summary, updated_at)
            VALUES (?, ?, ?, ?, ?, 'pending', 0, ?, ?)
            """,
            (task_id, run_id, phase, role, name, input_summary, now),
        )
        con.commit()
    return task_id


def update_task(task_id: str, **fields: Any) -> None:
    _ensure_initialized()
    allowed = {
        "status", "attempt", "input_summary", "output_summary",
        "artifact", "error", "metrics", "started_at",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return
    updates["updated_at"] = utc_now()
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    with _conn() as con:
        con.execute(
            f"UPDATE team_tasks SET {set_clause} WHERE id = ?",
            (*updates.values(), task_id),
        )
        con.commit()


def list_tasks(run_id: str) -> List[Dict[str, Any]]:
    _ensure_initialized()
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM team_tasks WHERE run_id = ? ORDER BY updated_at ASC", (run_id,)
        ).fetchall()
    out = []
    for row in rows:
        data = dict(row)
        if data.get("metrics"):
            try:
                data["metrics"] = json.loads(data["metrics"])
            except Exception:
                data["metrics"] = {}
        out.append(data)
    return out


# ============================================
# Events
# ============================================
def add_event(run_id: str, topic: str, payload: Dict[str, Any]) -> None:
    _ensure_initialized()
    now = utc_now()
    with _conn() as con:
        con.execute(
            "INSERT INTO team_events (run_id, topic, payload, created_at) VALUES (?, ?, ?, ?)",
            (run_id, topic, json.dumps(payload, ensure_ascii=False, default=str), now),
        )
        con.commit()


def list_events(run_id: str, limit: int = 200) -> List[Dict[str, Any]]:
    _ensure_initialized()
    with _conn() as con:
        rows = con.execute(
            "SELECT * FROM team_events WHERE run_id = ? ORDER BY id DESC LIMIT ?",
            (run_id, limit),
        ).fetchall()
    out = []
    for row in reversed(rows):
        data = dict(row)
        try:
            data["payload"] = json.loads(data["payload"])
        except Exception:
            data["payload"] = {"raw": data["payload"]}
        out.append(data)
    return out
