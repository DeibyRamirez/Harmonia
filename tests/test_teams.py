"""Pruebas del motor de equipos (modo proyecto) de Harmonia.

Cubren: aislamiento de workspace, tools de construcción, política de modelos
(sin Anthropic/Claude), orquestador con gates y bucle de corrección QA, y la
API de equipos. No requieren red ni LLM real: el cliente LLM se sustituye.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.teams import state
from src.teams.llm import LLMResponse, ToolCall
from src.teams.roles import RoleSpec
from src.teams.tools import Workspace, WorkspaceError, tool_run_tests


# ============================================================
# Workspace y tools
# ============================================================
def test_workspace_rechaza_traversal_y_absolutas(tmp_path):
    ws = Workspace(str(tmp_path))
    with pytest.raises(WorkspaceError):
        ws.resolve("../fuera.txt")
    with pytest.raises(WorkspaceError):
        ws.resolve("C:/absoluto.txt")
    assert ws.resolve("docs/a.txt") == (tmp_path / "docs" / "a.txt").resolve()


def test_tools_archivos(tmp_path):
    ws = Workspace(str(tmp_path))
    from src.teams.tools import (
        execute_tool,
        tool_apply_patch,
        tool_list_files,
        tool_read_file,
    )

    assert "creado" in execute_tool(ws, "make_dir", {"path": "docs"})
    assert "escrito" in execute_tool(ws, "write_file", {"path": "docs/a.md", "content": "hola mundo"})
    assert "hola mundo" in tool_read_file(ws, {"path": "docs/a.md"})
    assert "aplicado" in tool_apply_patch(ws, {"path": "docs/a.md", "old": "mundo", "new": "equipo"})
    assert "equipo" in tool_read_file(ws, {"path": "docs/a.md"})
    listing = tool_list_files(ws, {"path": "."})
    assert "docs/a.md" in listing

    # apply_patch con texto ausente o duplicado debe fallar con error claro
    out = execute_tool(ws, "apply_patch", {"path": "docs/a.md", "old": "nada", "new": "x"})
    assert out.startswith("ERROR")
    execute_tool(ws, "write_file", {"path": "docs/b.md", "content": "repetido repetido"})
    out = execute_tool(ws, "apply_patch", {"path": "docs/b.md", "old": "repetido", "new": "x"})
    assert "aparece 2 veces" in out


def test_tool_run_tests_real(tmp_path):
    ws = Workspace(str(tmp_path))
    ws.ensure()
    (tmp_path / "test_muestra.py").write_text(
        "def test_uno():\n    assert 1 + 1 == 2\n", encoding="utf-8"
    )
    result = json.loads(tool_run_tests(ws, {}))
    assert result["exit_code"] == 0
    assert result["passed"] == 1


# ============================================================
# Política de modelos (sin Anthropic/Claude)
# ============================================================
def test_team_llm_rechaza_claude(monkeypatch):
    from src.teams.llm import TeamLLM

    monkeypatch.setattr(
        "src.teams.llm.LLMConfig.resolve_model",
        lambda selection: {
            "selection": selection,
            "slot": None,
            "provider": "anthropic",
            "model": "claude-sonnet-4",
            "effective_model": "claude-sonnet-4",
            "timeout": 300,
            "params": {"model": "claude-sonnet-4"},
        },
    )
    with pytest.raises(ValueError, match="no permitido"):
        TeamLLM(model="anthropic:claude-sonnet-4")


# ============================================================
# Orquestador con LLM simulado
# ============================================================
class FakeLLM:
    """Cliente LLM guionado por rol.

    La primera llamada de una instancia devuelve las tool calls guionadas;
    las siguientes devuelven el texto final. Las variantes por número de
    aparición del rol permiten simular correcciones (constructor v1/v2).
    """

    counters: dict = {}

    def __init__(self, model=None, temperature=None, max_tokens=None, timeout=None):
        self.model = model
        self._tool_calls_sent = False

    def chat(self, messages, tools):
        system = next(
            (m.get("content", "") for m in messages if m.get("role") == "system"), ""
        )
        role_key = _role_key_from_system(system)
        scripts = _SCRIPT_VARIANTS.get(role_key, _SCRIPT_VARIANTS["*"])
        idx = FakeLLM.counters.get(role_key, 0)
        FakeLLM.counters[role_key] = idx + 1
        if isinstance(scripts, dict):
            variant = scripts.get(idx, scripts.get("default"))
        else:
            variant = scripts[idx] if idx < len(scripts) else scripts[-1]
        if not variant:
            return LLMResponse(text="(final simulado)", tool_calls=[], finish_reason="stop", usage={})
        calls, final = variant
        if calls and not self._tool_calls_sent:
            self._tool_calls_sent = True
            return LLMResponse(
                text="",
                tool_calls=[
                    ToolCall(id=f"c{idx}-{i}", name=name, arguments=args)
                    for i, (name, args) in enumerate(calls)
                ],
                finish_reason="tool_calls",
                usage={},
            )
        return LLMResponse(text=final or "(final)", tool_calls=[], finish_reason="stop", usage={})


def _role_key_from_system(system: str) -> str:
    for key in _ROLE_FRAGMENTS:
        if key in system:
            return key
    return "*"


_ROLE_FRAGMENTS = [
    "Coordinador Técnico",
    "Analista de Requisitos",
    "Arquitecto de Software",
    "Desarrollador Constructor",
    "Ingeniero QA",
    "Revisor de Código",
    "Documentador Técnico",
]

PLAN_MD = "# Plan de equipo\nObjetivo, tareas y DoD.\n"
REQ_MD = "# Requisitos\nC1: El proyecto debe existir.\n"
ARCH_MD = "# Arquitectura\ncodigo/app.py + codigo/tests.\n"
APP_V1 = "def sumar(a, b):\n    return 3\n"
APP_V2 = "def sumar(a, b):\n    return a + b\n"
TEST_MD = (
    "import sys\n"
    "from pathlib import Path\n"
    "sys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n"
    "def test_suma():\n"
    "    from app import sumar\n"
    "    assert sumar(2, 2) == 4\n"
)
QA_MD = "# Informe QA\nPruebas ejecutadas.\n"
REVIEW_OK = "VEREDICTO: APROBADO\nSin hallazgos.\n"
REVIEW_NO = "VEREDICTO: RECHAZADO\nCrítico: suma incorrecta.\n"

_SCRIPT_VARIANTS = {
    "Coordinador Técnico": [([("make_dir", {"path": "documentacion"}), ("write_file", {"path": "documentacion/00-plan.md", "content": PLAN_MD})], "plan listo")],
    "Analista de Requisitos": [([("write_file", {"path": "documentacion/01-requisitos.md", "content": REQ_MD})], "requisitos listos")],
    "Arquitecto de Software": [([("write_file", {"path": "documentacion/02-arquitectura.md", "content": ARCH_MD})], "arquitectura lista")],
    "Desarrollador Constructor": {
        0: ([("write_file", {"path": "codigo/app.py", "content": APP_V1})], "app v1"),
        "default": ([("write_file", {"path": "codigo/app.py", "content": APP_V2})], "app v2"),
    },
    "Ingeniero QA": [
        (
            [
                ("write_file", {"path": "codigo/tests/test_app.py", "content": TEST_MD}),
                ("write_file", {"path": "documentacion/06-qa.md", "content": QA_MD}),
            ],
            "qa ok",
        )
    ],
    "Revisor de Código": [([("write_file", {"path": "documentacion/07-revision.md", "content": REVIEW_OK})], "aprobado")],
    "Documentador Técnico": [
        (
            [
                ("write_file", {"path": "documentacion/README.md", "content": "# README\n"}),
                ("write_file", {"path": "documentacion/03-desarrollo.md", "content": "# Desarrollo\n"}),
                ("write_file", {"path": "documentacion/04-arquitectura-resumen.md", "content": "# Resumen\n"}),
                ("write_file", {"path": "documentacion/05-changelog.md", "content": "# Changelog\n"}),
            ],
            "documentación lista",
        )
    ],
    "*": [([], "final genérico")],
}


def _reset_fake():
    FakeLLM.counters.clear()
    _SCRIPT_VARIANTS["Desarrollador Constructor"] = {
        0: ([("write_file", {"path": "codigo/app.py", "content": APP_V1})], "app v1"),
        "default": ([("write_file", {"path": "codigo/app.py", "content": APP_V2})], "app v2"),
    }
    _SCRIPT_VARIANTS["Ingeniero QA"] = [
        (
            [
                ("write_file", {"path": "codigo/tests/test_app.py", "content": TEST_MD}),
                ("write_file", {"path": "documentacion/06-qa.md", "content": QA_MD}),
            ],
            "qa ok",
        )
    ]


@pytest.fixture(autouse=True)
def _isolate_db(tmp_path, monkeypatch):
    monkeypatch.setenv("TEAMS_DB", str(tmp_path / "teams_test.db"))
    _reset_fake()
    yield
    _reset_fake()


def _happy_scripts():
    return dict(_SCRIPT_VARIANTS)


def test_orquestador_camino_feliz(tmp_path, monkeypatch):
    from src.teams import orchestrator

    monkeypatch.setattr(orchestrator, "TeamLLM", FakeLLM)
    _SCRIPT_VARIANTS["Desarrollador Constructor"] = [
        ([("write_file", {"path": "codigo/app.py", "content": APP_V2})], "app v2")
    ]
    project = tmp_path / "proyecto_demo"
    run_id = state.create_run("Demo", "Crear un mini proyecto con app y pruebas.", str(project))

    orchestrator.run_team(run_id)

    run = state.get_run(run_id)
    assert run["status"] == "completed", run.get("error")
    assert (project / "codigo" / "app.py").is_file()
    assert (project / "documentacion" / "README.md").is_file()
    assert (project / "documentacion" / "07-revision.md").is_file()
    assert (project / "codigo" / "tests" / "test_app.py").is_file()

    tasks = state.list_tasks(run_id)
    phases = [t["phase"] for t in tasks]
    assert phases.count("implementacion") == 1
    assert phases.count("qa") == 1
    assert any(t["status"] == "completed" for t in tasks)
    events = state.list_events(run_id)
    topics = {e["topic"] for e in events}
    assert "run.completed" in topics
    assert "gate.failed" not in topics


def test_orquestador_bucle_qa_corrige(tmp_path, monkeypatch):
    """QA escribe una prueba que falla con app v1; el gate reenvía al
    constructor, que corrige; las pruebas vuelven a verde."""
    from src.teams import orchestrator

    monkeypatch.setattr(orchestrator, "TeamLLM", FakeLLM)
    _SCRIPT_VARIANTS["Ingeniero QA"] = {
        0: (
            [
                ("write_file", {"path": "codigo/tests/test_app.py", "content": TEST_MD}),
                ("write_file", {"path": "documentacion/06-qa.md", "content": QA_MD}),
            ],
            "tests que fallan con app v1",
        ),
        "default": ([("write_file", {"path": "documentacion/06-qa.md", "content": QA_MD})], "qa ok"),
    }
    _SCRIPT_VARIANTS["Desarrollador Constructor"] = {
        0: ([("write_file", {"path": "codigo/app.py", "content": APP_V1})], "app v1"),
        "default": ([("write_file", {"path": "codigo/app.py", "content": APP_V2})], "app corregida"),
    }

    project = tmp_path / "proyecto_ciclo"
    run_id = state.create_run("Ciclo", "Proyecto con ciclo de corrección.", str(project))

    orchestrator.run_team(run_id)

    run = state.get_run(run_id)
    assert run["status"] == "completed", run.get("error")
    assert run["cycle"] >= 1  # hubo al menos una corrección
    assert "return a + b" in (project / "codigo" / "app.py").read_text(encoding="utf-8")
    events = state.list_events(run_id)
    assert any(e["topic"] == "gate.failed" for e in events)
    assert any(e["topic"] == "cycle.rewind" for e in events)


def test_orquestador_falla_si_no_hay_entregables(tmp_path, monkeypatch):
    from src.teams import orchestrator

    monkeypatch.setattr(orchestrator, "TeamLLM", FakeLLM)
    _SCRIPT_VARIANTS["Coordinador Técnico"] = [([], "no escribo nada")]
    project = tmp_path / "proyecto_vacio"
    run_id = state.create_run("Vacio", "Proyecto sin plan.", str(project))

    orchestrator.run_team(run_id)

    run = state.get_run(run_id)
    assert run["status"] == "failed"
    assert "Entregables faltantes" in (run["error"] or "")


def test_orquestador_single_task(tmp_path, monkeypatch):
    from src.teams import orchestrator

    monkeypatch.setattr(orchestrator, "TeamLLM", FakeLLM)
    _SCRIPT_VARIANTS["AGENTE UNICO"] = [
        ([("write_file", {"path": "resultado.txt", "content": "ok"})], "tarea lista")
    ]
    project = tmp_path / "proyecto_tarea"
    run_id = state.create_run(
        "Tarea unica",
        "Escribe resultado.txt con contenido ok.",
        str(project),
        {"mode": "single_task", "system_prompt": "AGENTE UNICO: completa la tarea."},
    )

    orchestrator.run_team(run_id)

    run = state.get_run(run_id)
    assert run["status"] == "completed", run.get("error")
    assert (project / "resultado.txt").is_file()
    tasks = state.list_tasks(run_id)
    assert len(tasks) == 1
    assert tasks[0]["phase"] == "tarea"
    assert any(e["topic"] == "run.completed" for e in state.list_events(run_id))


def test_run_ya_terminado_no_se_reejecuta(tmp_path, monkeypatch):
    from src.teams import orchestrator

    monkeypatch.setattr(orchestrator, "TeamLLM", FakeLLM)
    project = tmp_path / "proyecto_repeat"
    run_id = state.create_run("Repeat", "Proyecto repetible.", str(project))
    orchestrator.run_team(run_id)
    before = len(state.list_tasks(run_id))
    orchestrator.run_team(run_id)
    after = len(state.list_tasks(run_id))
    assert before == after


# ============================================================
# API de equipos
# ============================================================
def test_api_teams_crud(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from src.api.main import create_app
    from src.api.routes import teams as teams_routes

    monkeypatch.setenv("TEAMS_DB", str(tmp_path / "teams_api.db"))
    state.init_db()

    app = create_app()

    def _noop_run(run_id: str) -> None:
        state.update_run(run_id, status="completed", phase="done", finished_at=state.utc_now())

    monkeypatch.setattr(teams_routes, "run_team", _noop_run)
    client = TestClient(app)

    resp = client.post(
        "/teams/runs",
        json={"name": "Api", "goal": "Proyecto de prueba de la API de equipos.", "workspace": str(tmp_path / "ws_api")},
    )
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["id"]

    assert client.get(f"/teams/runs/{run_id}").status_code == 200
    assert client.post(f"/teams/runs/{run_id}/start").status_code == 200
    import time

    for _ in range(40):
        if client.get(f"/teams/runs/{run_id}").json()["status"] == "completed":
            break
        time.sleep(0.05)
    assert client.get(f"/teams/runs/{run_id}").json()["status"] == "completed"
    assert client.get(f"/teams/runs/{run_id}/tasks").json() == []
    assert client.get("/teams/runs").status_code == 200
    assert client.post(f"/teams/runs/{run_id}/resume").status_code == 409  # no está pausado


def test_api_workspace_por_defecto_en_proyectos(tmp_path, monkeypatch):
    """Sin workspace explícito, el proyecto se crea en Proyectos/<titulo>."""
    from fastapi.testclient import TestClient

    from src.api.main import create_app
    from src.api.routes import teams as teams_routes

    monkeypatch.setenv("TEAMS_DB", str(tmp_path / "teams_api2.db"))
    monkeypatch.setenv("TEAMS_PROJECTS_DIR", str(tmp_path / "MisProyectos"))
    state.init_db()

    app = create_app()

    def _noop_run(run_id: str) -> None:
        state.update_run(run_id, status="completed", phase="done", finished_at=state.utc_now())

    monkeypatch.setattr(teams_routes, "run_team", _noop_run)
    client = TestClient(app)

    resp = client.post(
        "/teams/runs",
        json={"name": "Peluquería Reservas", "goal": "Proyecto de prueba del layout por defecto."},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["workspace"].endswith("peluqueria-reservas")
    assert "MisProyectos" in data["workspace"]
