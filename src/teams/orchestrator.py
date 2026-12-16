"""Orquestador del equipo: fases, gates deterministas, bucles y reanudación."""
from __future__ import annotations

import json
import traceback
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from loguru import logger

from src.teams import state
from src.teams.agent import AgentResult, PauseRequested, run_agent
from src.teams.llm import TeamLLM, TeamLLMError
from src.teams.roles import MAX_CYCLES, PHASES, RoleSpec, get_role, phase_index
from src.teams.tools import Workspace, tool_list_files, tool_read_file, tool_run_tests

CONTEXT_DOCS = (
    "documentacion/00-plan.md",
    "documentacion/01-requisitos.md",
    "documentacion/02-arquitectura.md",
    "documentacion/06-qa.md",
    "documentacion/07-revision.md",
)
CONTEXT_DOCS_BY_PHASE: Dict[str, tuple] = {
    "plan": (),
    "requisitos": ("documentacion/00-plan.md",),
    "arquitectura": ("documentacion/00-plan.md", "documentacion/01-requisitos.md"),
    "implementacion": (
        "documentacion/00-plan.md",
        "documentacion/01-requisitos.md",
        "documentacion/02-arquitectura.md",
        "documentacion/02a-anexo-contratos.md",
    ),
    "qa": (
        "documentacion/01-requisitos.md",
        "documentacion/02-arquitectura.md",
        "documentacion/02a-anexo-contratos.md",
    ),
    "revision": ("documentacion/01-requisitos.md", "documentacion/06-qa.md"),
    "documentacion": (
        "documentacion/00-plan.md",
        "documentacion/01-requisitos.md",
        "documentacion/02-arquitectura.md",
        "documentacion/02a-anexo-contratos.md",
        "documentacion/06-qa.md",
        "documentacion/07-revision.md",
    ),
    "tarea": (),
}
CONTEXT_DOC_MAX_CHARS = 4000
CONTEXT_TOTAL_MAX_CHARS = 16000


class GateError(RuntimeError):
    """Un gate determinista falló."""


def _model_for(run_config: Dict[str, Any], role: RoleSpec) -> str:
    models = run_config.get("models") or {}
    if isinstance(models, dict):
        value = models.get(role.key) or models.get(role.name)
        if value:
            return str(value)
    return role.model


def _role_for(phase_spec: Dict[str, Any], run_config: Dict[str, Any]) -> RoleSpec:
    """Devuelve una copia del rol con overrides del run (sin mutar ROLES global)."""
    role = get_role(phase_spec["role"])
    changes: Dict[str, Any] = {}
    tools_override = (run_config.get("tools") or {}).get(role.key)
    if tools_override:
        changes["tools"] = list(tools_override)
    overrides = run_config.get("role_overrides") or {}
    if isinstance(overrides, dict):
        override = overrides.get(role.key) or overrides.get(role.name) or {}
        if isinstance(override, dict):
            for key in ("max_tool_calls", "max_tokens"):
                if override.get(key) is not None:
                    changes[key] = int(override[key])
            if override.get("temperature") is not None:
                changes["temperature"] = float(override["temperature"])
            if isinstance(override.get("tools"), list) and not tools_override:
                changes["tools"] = list(override["tools"])
    return role.clone(**changes) if changes else role


def _check_paused(run_id: str) -> None:
    run = state.get_run(run_id)
    if run and run.get("pause_requested"):
        raise PauseRequested("Pausa solicitada por el usuario")


def _emit(run_id: str, topic: str, payload: Dict[str, Any]) -> None:
    state.add_event(run_id, topic, payload)


def build_context(
    run: Dict[str, Any],
    ws: Workspace,
    phase: str,
    feedback: str = "",
    run_config: Optional[Dict[str, Any]] = None,
) -> str:
    config = run_config or {}
    parts: List[str] = [f"# Objetivo del proyecto\n{run['goal']}"]
    try:
        parts.append(f"# Estructura actual del proyecto\n{tool_list_files(ws, {'path': '.'})}")
    except Exception as e:  # noqa: BLE001
        parts.append(f"# Estructura actual\n(no disponible: {e})")
    try:
        doc_max = int(config.get("context_doc_max_chars") or CONTEXT_DOC_MAX_CHARS)
        total_max = int(config.get("context_max_chars") or CONTEXT_TOTAL_MAX_CHARS)
    except (TypeError, ValueError):
        doc_max, total_max = CONTEXT_DOC_MAX_CHARS, CONTEXT_TOTAL_MAX_CHARS
    doc_max = max(500, doc_max)
    total_max = max(1000, total_max)
    phase_docs = CONTEXT_DOCS_BY_PHASE.get(phase, CONTEXT_DOCS)
    total = 0
    docs = []
    for doc in phase_docs:
        try:
            content = tool_read_file(ws, {"path": doc})
        except Exception:
            continue
        if content:
            docs.append(f"# {doc}\n{content[:doc_max]}")
            total += len(content)
            if total >= total_max:
                docs.append("... (contexto de documentación truncado)")
                break
    if docs:
        parts.append("\n\n".join(docs))
    if feedback:
        parts.append(f"# Feedback del gate anterior (CORRIGE ESTO)\n{feedback}")
    return "\n\n".join(parts)


def _gate_files(ws: Workspace, outputs: List[str]) -> None:
    missing = []
    for rel in outputs:
        try:
            path = ws.resolve(rel)
        except Exception:
            missing.append(rel)
            continue
        if not path.is_file() or path.stat().st_size == 0:
            missing.append(rel)
    if missing:
        raise GateError(f"Entregables faltantes o vacíos: {', '.join(missing)}")


def _gate_tests(ws: Workspace, run_config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    config = run_config or {}
    args: Dict[str, Any] = {}
    if config.get("test_command"):
        args["command"] = str(config["test_command"])
    if config.get("test_timeout"):
        args["timeout"] = int(config["test_timeout"])
    result = json.loads(tool_run_tests(ws, args))
    if result.get("exit_code") != 0 or int(result.get("collected") or 0) == 0:
        raise GateError(
            f"Pruebas no superadas: exit_code={result.get('exit_code')} "
            f"collected={result.get('collected')} passed={result.get('passed')} "
            f"failed={result.get('failed')}.\nSalida:\n{result.get('tail', '')[-1500:]}"
        )
    return result


def _gate_verdict(ws: Workspace) -> None:
    try:
        content = tool_read_file(ws, {"path": "documentacion/07-revision.md"})
    except Exception as e:
        raise GateError(f"No existe el informe de revisión: {e}")
    if "VEREDICTO: APROBADO" not in content:
        raise GateError(
            "El revisor no aprobó (se espera 'VEREDICTO: APROBADO' en documentacion/07-revision.md)"
        )


def _run_gate(
    ws: Workspace, phase_spec: Dict[str, Any], run_config: Optional[Dict[str, Any]] = None
) -> Optional[Dict[str, Any]]:
    gate = phase_spec["gate"]
    if gate == "files":
        _gate_files(ws, phase_spec.get("outputs") or [])
    elif gate == "tests":
        return _gate_tests(ws, run_config)
    elif gate == "verdict":
        _gate_verdict(ws)
    else:
        raise GateError(f"Gate desconocido: {gate}")
    return None


def _run_phase(
    run: Dict[str, Any],
    ws: Workspace,
    phase_spec: Dict[str, Any],
    role: RoleSpec,
    feedback: str,
    run_config: Dict[str, Any],
) -> AgentResult:
    run_id = run["id"]
    phase = phase_spec["phase"]
    task_id = state.create_task(run_id, phase, role.key, f"{phase} ({role.name})", feedback[:2000])
    state.update_task(task_id, status="running", started_at=state.utc_now())
    _emit(run_id, "task.started", {"task_id": task_id, "phase": phase, "role": role.key})

    context = build_context(run, ws, phase, feedback, run_config)
    llm_kwargs: Dict[str, Any] = {
        "model": _model_for(run_config, role),
        "temperature": role.temperature,
        "max_tokens": role.max_tokens,
        "timeout": int(run_config.get("timeout") or 180),
    }
    if run_config.get("max_token_ceiling"):
        llm_kwargs["max_token_ceiling"] = int(run_config["max_token_ceiling"])
    llm = TeamLLM(**llm_kwargs)
    started = state.utc_now()
    try:
        result = run_agent(
            role=role,
            task=phase_spec.get("task") or role.objective,
            context=context,
            workspace=ws,
            llm=llm,
            on_event=lambda topic, payload: _emit(run_id, topic, {**payload, "task_id": task_id}),
            check_pause=lambda: _check_paused(run_id),
        )
    except PauseRequested:
        state.update_task(task_id, status="paused")
        raise
    except RuntimeError as e:
        # El agente agotó su presupuesto o quedó en un bucle: se trata como
        # fallo de gate para que el orquestador reintente la fase con feedback.
        state.update_task(task_id, status="failed", error=str(e), metrics=json.dumps({"started": started}))
        _emit(run_id, "task.failed", {"task_id": task_id, "phase": phase, "error": str(e)})
        raise GateError(f"El agente {role.key} no completó la tarea: {e}") from e
    except Exception as e:
        state.update_task(task_id, status="failed", error=str(e), metrics=json.dumps({"started": started}))
        _emit(run_id, "task.failed", {"task_id": task_id, "phase": phase, "error": str(e)})
        raise

    state.update_task(
        task_id,
        status="completed",
        output_summary=result.final[:2000],
        metrics=json.dumps({"usage": result.usage, "tool_calls": len(result.tool_calls)}),
    )
    _emit(
        run_id,
        "task.completed",
        {
            "task_id": task_id,
            "phase": phase,
            "role": role.key,
            "tool_calls": len(result.tool_calls),
            "usage": result.usage,
        },
    )
    return result


def run_team(run_id: str) -> None:
    """Ejecuta el flujo del equipo hasta terminar, pausarse o fallar."""
    state.init_db()
    run = state.get_run(run_id)
    if not run:
        raise ValueError(f"Run no encontrado: {run_id}")
    run_config = run.get("config") or {}
    max_cycles = int(run_config.get("max_cycles") or MAX_CYCLES)
    ws = Workspace(run["workspace"])
    ws.ensure()

    # Estructura estándar del proyecto (codigo/documentacion/herramientas/referencias)
    if run_config.get("scaffold", True):
        from src.teams.layout import scaffold_project

        created = scaffold_project(ws.root)
        _emit(run_id, "run.scaffolded", {"dirs": [str(p.name) for p in created]})

    if run.get("status") in ("completed", "failed"):
        logger.info(f"TeamRun {run_id}: ya terminó ({run['status']})")
        return

    if run_config.get("mode") == "single_task":
        _run_single_task(run, ws, run_config)
        return

    state.update_run(run_id, status="running", started_at=state.utc_now(), error=None)
    _emit(run_id, "run.started", {"run_id": run_id})

    index = int(run.get("phase_index") or 0)
    cycle = int(run.get("cycle") or 0)
    feedback = str(run.get("feedback") or "")
    last_tests: Optional[Dict[str, Any]] = None
    try:
        while index < len(PHASES):
            _check_paused(run_id)
            phase_spec = PHASES[index]
            phase = phase_spec["phase"]
            role = _role_for(phase_spec, run_config)
            state.update_run(run_id, phase=phase, phase_index=index, cycle=cycle)

            # Reanudación: si la fase ya pasó su gate, saltarla
            if run.get("status") == "paused" and phase_completed(ws, phase_spec, run_config):
                _emit(run_id, "phase.skipped", {"phase": phase})
                index += 1
                continue

            _emit(run_id, "phase.started", {"phase": phase, "role": role.key, "cycle": cycle})
            try:
                _run_phase(run, ws, phase_spec, role, feedback, run_config)
                gate_result = _run_gate(ws, phase_spec, run_config)
                if phase_spec.get("gate") == "tests" and gate_result:
                    last_tests = gate_result
            except PauseRequested:
                state.update_run(run_id, status="paused", phase=phase, phase_index=index, feedback=feedback or None)
                _emit(run_id, "run.paused", {"phase": phase})
                return
            except GateError as e:
                _emit(run_id, "gate.failed", {"phase": phase, "error": str(e)})
                feedback = str(e)
                state.update_run(run_id, feedback=feedback)
                on_fail = phase_spec.get("on_fail")
                if on_fail and on_fail[1] == "cycle":
                    if cycle >= max_cycles:
                        raise RuntimeError(
                            f"Ciclos de corrección agotados ({max_cycles}) en la fase {phase}: {e}"
                        ) from e
                    cycle += 1
                    target = phase_index(on_fail[0])
                    _emit(run_id, "cycle.rewind", {"from": phase, "to": on_fail[0], "cycle": cycle})
                    index = target
                    continue
                raise RuntimeError(f"Gate fallido en la fase {phase}: {e}") from e
            except TeamLLMError as e:
                raise RuntimeError(f"Fallo de modelo en la fase {phase}: {e}") from e

            feedback = ""
            state.update_run(run_id, feedback="")
            index += 1

        # Gate final: reutiliza el resultado del gate de tests si existe; si no, ejecuta una vez
        try:
            if last_tests is not None:
                final_tests = last_tests
                _emit(
                    run_id,
                    "run.final_tests",
                    {
                        "exit_code": final_tests.get("exit_code"),
                        "passed": final_tests.get("passed"),
                        "cached": True,
                    },
                )
            else:
                test_args: Dict[str, Any] = {}
                if run_config.get("test_command"):
                    test_args["command"] = str(run_config["test_command"])
                if run_config.get("test_timeout"):
                    test_args["timeout"] = int(run_config["test_timeout"])
                final_tests = json.loads(tool_run_tests(ws, test_args))
                _emit(
                    run_id,
                    "run.final_tests",
                    {
                        "exit_code": final_tests.get("exit_code"),
                        "passed": final_tests.get("passed"),
                        "cached": False,
                    },
                )
        except Exception:
            final_tests = {}

        state.update_run(run_id, status="completed", phase="done", phase_index=len(PHASES), finished_at=state.utc_now(), feedback="")
        _emit(run_id, "run.completed", {"run_id": run_id, "final_tests": final_tests})
        logger.info(f"TeamRun {run_id}: completado en {len(PHASES)} fases")
    except PauseRequested:
        state.update_run(run_id, status="paused", phase_index=index, feedback=feedback or None)
        _emit(run_id, "run.paused", {"phase": PHASES[index]["phase"] if index < len(PHASES) else "done"})
    except Exception as e:
        logger.error(f"TeamRun {run_id} falló: {e}")
        logger.error(traceback.format_exc())
        state.update_run(run_id, status="failed", error=str(e), finished_at=state.utc_now(), feedback=feedback or str(e))
        _emit(run_id, "run.failed", {"error": str(e)})


def _run_single_task(run: Dict[str, Any], ws: Workspace, run_config: Dict[str, Any]) -> None:
    """Modo 'single_task': un solo agente ejecuta una tarea puntual en el workspace.

    Reutiliza la persistencia de runs/tareas/eventos para conservar la
    trazabilidad, sin pasar por el pipeline de 7 fases.
    """
    from src.teams.agent import run_agent as run_single_agent
    from src.teams.llm import TeamLLM as _TeamLLM
    from src.teams.roles import DEFAULT_MODEL, RoleSpec

    run_id = run["id"]
    model = str(run_config.get("model") or DEFAULT_MODEL)
    tools_list = list(
        run_config.get("tools")
        or ["make_dir", "write_file", "apply_patch", "read_file", "list_files", "search_files"]
    )
    role = RoleSpec(
        key="agente",
        name=str(run_config.get("agent_name") or "Agente"),
        objective=run["goal"],
        system_prompt=str(
            run_config.get("system_prompt")
            or (
                "Eres un asistente experto que completa tareas usando herramientas "
                "de archivos dentro del proyecto. Trabaja solo dentro del workspace, "
                "escribe archivos completos y verifica tu trabajo antes de terminar."
            )
        ),
        tools=tools_list,
        model=model,
        max_tool_calls=int(run_config.get("max_tool_calls") or 30),
        max_tokens=int(run_config.get("max_tokens") or 6000),
        temperature=float(run_config.get("temperature") or 0.2),
    )

    state.update_run(run_id, status="running", phase="tarea", started_at=state.utc_now(), error=None)
    _emit(run_id, "run.started", {"run_id": run_id, "mode": "single_task"})
    task_id = state.create_task(run_id, "tarea", "agente", run["name"], "")
    state.update_task(task_id, status="running", started_at=state.utc_now())
    _emit(run_id, "task.started", {"task_id": task_id, "phase": "tarea", "role": "agente"})

    llm = _TeamLLM(
        model=model,
        temperature=role.temperature,
        max_tokens=role.max_tokens,
        timeout=int(run_config.get("timeout") or 180),
    )
    try:
        result = run_single_agent(
            role=role,
            task=run["goal"],
            context="",
            workspace=ws,
            llm=llm,
            on_event=lambda topic, payload: _emit(run_id, topic, {**payload, "task_id": task_id}),
            check_pause=lambda: _check_paused(run_id),
        )
    except PauseRequested:
        state.update_task(task_id, status="paused")
        state.update_run(run_id, status="paused", phase="tarea")
        _emit(run_id, "run.paused", {"phase": "tarea"})
        return
    except Exception as e:
        state.update_task(task_id, status="failed", error=str(e))
        state.update_run(run_id, status="failed", error=str(e), finished_at=state.utc_now())
        _emit(run_id, "run.failed", {"error": str(e)})
        return

    state.update_task(
        task_id,
        status="completed",
        output_summary=result.final[:2000],
        metrics=json.dumps({"usage": result.usage, "tool_calls": len(result.tool_calls)}),
    )
    state.update_run(
        run_id, status="completed", phase="done", phase_index=1, finished_at=state.utc_now()
    )
    _emit(
        run_id,
        "run.completed",
        {"run_id": run_id, "tool_calls": len(result.tool_calls), "usage": result.usage},
    )
    logger.info(f"TeamRun {run_id} (single_task): completado")


def phase_completed(
    ws: Workspace, phase_spec: Dict[str, Any], run_config: Optional[Dict[str, Any]] = None
) -> bool:
    """Comprobación idempotente para reanudar sin repetir fases completas."""
    gate = phase_spec["gate"]
    try:
        if gate == "files":
            _gate_files(ws, phase_spec.get("outputs") or [])
            return True
        if gate == "tests":
            _gate_tests(ws, run_config)
            return True
        if gate == "verdict":
            _gate_verdict(ws)
            return True
    except GateError:
        return False
    return False
