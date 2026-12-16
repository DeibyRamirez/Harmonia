"""API del motor de equipos (modo proyecto).

Endpoints:
- POST /teams/runs            crear run (nombre, objetivo, workspace, config)
- POST /teams/runs/{id}/start lanzar en hilo de fondo
- POST /teams/runs/{id}/pause pausar (entre pasos de agente)
- POST /teams/runs/{id}/resume reanudar
- POST /teams/runs/{id}/retry  reintentar run fallido/pausado desde la fase fallida
- GET  /teams/runs            listar runs
- GET  /teams/runs/{id}       detalle con tareas
- GET  /teams/runs/{id}/events eventos/trazabilidad
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from src.teams import state
from src.teams.orchestrator import run_team

router = APIRouter(prefix="/teams", tags=["teams"])

# Threads activos por run (daemon; un solo hilo por run)
_running_threads: Dict[str, threading.Thread] = {}


class TeamRunCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    goal: str = Field(..., min_length=10, max_length=8000)
    workspace: Optional[str] = Field(
        default=None,
        description="Ruta absoluta opcional. Si se omite, se crea Proyectos/<titulo>/",
    )
    config: Optional[Dict[str, Any]] = Field(default=None)


class TeamRunResponse(BaseModel):
    id: str
    name: str
    goal: str
    workspace: str
    status: str
    phase: Optional[str] = None
    cycle: int = 0
    error: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None


class TeamRunRetry(BaseModel):
    from_phase: Optional[str] = Field(
        default=None,
        description="Fase opcional desde la que reintentar (por defecto la fase fallida guardada)",
    )


def _to_response(run: Dict[str, Any]) -> TeamRunResponse:
    return TeamRunResponse(
        id=run["id"],
        name=run["name"],
        goal=run["goal"],
        workspace=run["workspace"],
        status=run["status"],
        phase=run.get("phase"),
        cycle=int(run.get("cycle") or 0),
        error=run.get("error"),
        started_at=run.get("started_at"),
        finished_at=run.get("finished_at"),
    )


def _validate_workspace(raw: str) -> str:
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise HTTPException(400, "workspace debe ser una ruta absoluta")
    path.mkdir(parents=True, exist_ok=True)
    return str(path.resolve())


@router.post("/runs", response_model=TeamRunResponse, status_code=201)
def create_run(request: TeamRunCreate):
    state.init_db()
    from src.teams.layout import resolve_workspace

    workspace = str(resolve_workspace(request.name, request.workspace))
    workspace = _validate_workspace(workspace)
    run_id = state.create_run(request.name, request.goal, workspace, request.config)
    run = state.get_run(run_id)
    return _to_response(run)


@router.get("/runs", response_model=List[TeamRunResponse])
def list_runs(limit: int = 50):
    state.init_db()
    return [_to_response(run) for run in state.list_runs(limit=limit)]


@router.get("/runs/{run_id}", response_model=TeamRunResponse)
def get_run(run_id: str):
    state.init_db()
    run = state.get_run(run_id)
    if not run:
        raise HTTPException(404, f"Run no encontrado: {run_id}")
    return _to_response(run)


@router.get("/runs/{run_id}/tasks")
def get_run_tasks(run_id: str):
    state.init_db()
    if not state.get_run(run_id):
        raise HTTPException(404, f"Run no encontrado: {run_id}")
    return state.list_tasks(run_id)


@router.get("/runs/{run_id}/events")
def get_run_events(run_id: str, limit: int = 300):
    state.init_db()
    if not state.get_run(run_id):
        raise HTTPException(404, f"Run no encontrado: {run_id}")
    return state.list_events(run_id, limit=limit)


def _launch_worker(run_id: str) -> None:
    def _worker() -> None:
        try:
            run_team(run_id)
        finally:
            _running_threads.pop(run_id, None)

    t = threading.Thread(target=_worker, name=f"team-{run_id}", daemon=True)
    _running_threads[run_id] = t
    t.start()


def _ensure_no_active_thread(run_id: str) -> None:
    thread = _running_threads.get(run_id)
    if thread and thread.is_alive():
        raise HTTPException(409, "El run ya tiene un hilo activo")


@router.post("/runs/{run_id}/start", response_model=TeamRunResponse)
def start_run(run_id: str):
    state.init_db()
    run = state.get_run(run_id)
    if not run:
        raise HTTPException(404, f"Run no encontrado: {run_id}")
    if run["status"] == "running":
        raise HTTPException(409, "El run ya está en ejecución")
    _ensure_no_active_thread(run_id)
    _launch_worker(run_id)
    return _to_response(state.get_run(run_id) or run)


@router.post("/runs/{run_id}/pause", response_model=TeamRunResponse)
def pause_run(run_id: str):
    state.init_db()
    run = state.get_run(run_id)
    if not run:
        raise HTTPException(404, f"Run no encontrado: {run_id}")
    if run["status"] not in ("running", "paused"):
        raise HTTPException(409, f"El run no está en ejecución ({run['status']})")
    state.update_run(run_id, pause_requested=1)
    return _to_response(state.get_run(run_id) or run)


@router.post("/runs/{run_id}/resume", response_model=TeamRunResponse)
def resume_run(run_id: str):
    state.init_db()
    run = state.get_run(run_id)
    if not run:
        raise HTTPException(404, f"Run no encontrado: {run_id}")
    if run["status"] != "paused":
        raise HTTPException(409, f"Solo se puede reanudar un run pausado ({run['status']})")
    state.update_run(run_id, pause_requested=0)
    thread = _running_threads.get(run_id)
    if thread and thread.is_alive():
        # El hilo original detectará pause_requested=0 y seguirá.
        return _to_response(state.get_run(run_id) or run)

    _launch_worker(run_id)
    return _to_response(state.get_run(run_id) or run)


@router.post("/runs/{run_id}/retry", response_model=TeamRunResponse)
def retry_run(run_id: str, request: Optional[TeamRunRetry] = None):
    """Reintenta un run fallido o pausado desde la fase fallida (o `from_phase`)."""
    state.init_db()
    run = state.get_run(run_id)
    if not run:
        raise HTTPException(404, f"Run no encontrado: {run_id}")
    if run["status"] not in ("failed", "paused"):
        raise HTTPException(
            409, f"Solo se puede reintentar un run fallido o pausado ({run['status']})"
        )
    _ensure_no_active_thread(run_id)
    from_phase = request.from_phase if request else None
    try:
        updated = state.reset_run_for_retry(run_id, from_phase)
    except KeyError as e:
        raise HTTPException(400, f"Fase desconocida: {from_phase}") from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    _launch_worker(run_id)
    return _to_response(updated or run)
