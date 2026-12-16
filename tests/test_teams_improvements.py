"""Pruebas de las mejoras del motor de equipos.

Cubren: overrides de rol sin mutar globales, presupuesto de finalización,
techo de tokens configurable, aislamiento de pytest, gate de pruebas
configurable, contexto por fase, reutilización de tests en el chequeo final,
retry de runs fallidos (estado + API) y migración ligera de SQLite.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from src.teams import orchestrator, state
from src.teams.agent import _finalize_threshold
from src.teams.llm import LLMResponse, TeamLLM, ToolCall
from src.teams.roles import PHASES, ROLES
from src.teams.tools import Workspace, tool_run_tests

ROLE_FRAGMENTS = [
    "Coordinador Técnico",
    "Analista de Requisitos",
    "Arquitecto de Software",
    "Desarrollador Constructor",
    "Ingeniero QA",
    "Revisor de Código",
    "Documentador Técnico",
]

TEST_OK = (
    "import sys\n"
    "from pathlib import Path\n"
    "sys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n"
    "def test_suma():\n"
    "    from app import suma\n"
    "    assert suma(2, 2) == 4\n"
)
TEST_BAD = TEST_OK.replace("== 4", "== 5")


class ScriptedLLM:
    """Fake LLM guionado por rol (compatible con TeamLLM del orquestador)."""

    scripts: dict = {}
    counters: dict = {}
    seen: list = []

    def __init__(self, model=None, temperature=None, max_tokens=None, timeout=None, max_token_ceiling=None):
        self.model = model
        self._sent = False

    def chat(self, messages, tools):
        system = next((m.get("content", "") for m in messages if m.get("role") == "system"), "")
        role = next((k for k in ROLE_FRAGMENTS if k in system), "*")
        self.seen.append((role, [t["function"]["name"] for t in tools]))
        variants = self.scripts.get(role) or self.scripts.get("*") or [([], "final")]
        idx = self.counters.get(role, 0)
        self.counters[role] = idx + 1
        if isinstance(variants, dict):
            calls, final = variants.get(idx, variants.get("default", ([], "final")))
        else:
            calls, final = variants[idx] if idx < len(variants) else variants[-1]
        if calls and not self._sent:
            self._sent = True
            return LLMResponse(
                text="",
                tool_calls=[
                    ToolCall(id=f"t{idx}-{i}", name=name, arguments=args)
                    for i, (name, args) in enumerate(calls)
                ],
                finish_reason="tool_calls",
                usage={},
            )
        return LLMResponse(text=final, tool_calls=[], finish_reason="stop", usage={})


def _base_scripts() -> dict:
    return {
        "Coordinador Técnico": [([("write_file", {"path": "documentacion/00-plan.md", "content": "# Plan\n"})], "plan")],
        "Analista de Requisitos": [([("write_file", {"path": "documentacion/01-requisitos.md", "content": "# Req\nC1\n"})], "req")],
        "Arquitecto de Software": [([("write_file", {"path": "documentacion/02-arquitectura.md", "content": "# Arch\n"})], "arch")],
        "Desarrollador Constructor": [([("write_file", {"path": "codigo/app.py", "content": "def suma(a, b):\n    return a + b\n"})], "impl")],
        "Ingeniero QA": [
            (
                [
                    ("write_file", {"path": "codigo/tests/test_app.py", "content": TEST_OK}),
                    ("write_file", {"path": "documentacion/06-qa.md", "content": "# QA\n"}),
                ],
                "qa",
            )
        ],
        "Revisor de Código": [([("write_file", {"path": "documentacion/07-revision.md", "content": "VEREDICTO: APROBADO\n"})], "rev")],
        "Documentador Técnico": [
            (
                [
                    ("write_file", {"path": "documentacion/README.md", "content": "# README\n"}),
                    ("write_file", {"path": "documentacion/03-desarrollo.md", "content": "# Desarrollo\n"}),
                    ("write_file", {"path": "documentacion/04-arquitectura-resumen.md", "content": "# Resumen\n"}),
                    ("write_file", {"path": "documentacion/05-changelog.md", "content": "# Changelog\n"}),
                ],
                "docs",
            )
        ],
    }


def _use_scripts(monkeypatch, scripts: dict) -> None:
    ScriptedLLM.scripts = scripts
    ScriptedLLM.counters.clear()
    ScriptedLLM.seen.clear()
    monkeypatch.setattr(orchestrator, "TeamLLM", ScriptedLLM)


@pytest.fixture(autouse=True)
def _isolate_db(tmp_path, monkeypatch):
    monkeypatch.setenv("TEAMS_DB", str(tmp_path / "teams_improvements.db"))
    yield


# ============================================================
# 1) Presupuestos, overrides y tokens
# ============================================================
def test_role_override_no_muta_roles_globales():
    original_tools = list(ROLES["revisor"].tools)
    original_calls = ROLES["revisor"].max_tool_calls
    original_tokens = ROLES["revisor"].max_tokens

    role = orchestrator._role_for(
        {"role": "revisor"},
        {
            "tools": {"revisor": ["read_file", "write_file"]},
            "role_overrides": {"revisor": {"max_tool_calls": 99, "max_tokens": 1234, "temperature": 0.05}},
        },
    )

    assert role.tools == ["read_file", "write_file"]
    assert role.max_tool_calls == 99
    assert role.max_tokens == 1234
    assert role.temperature == 0.05
    # El RoleSpec global permanece intacto entre runs
    assert ROLES["revisor"].tools == original_tools
    assert ROLES["revisor"].max_tool_calls == original_calls
    assert ROLES["revisor"].max_tokens == original_tokens


def test_finalize_threshold_configurable(monkeypatch):
    monkeypatch.delenv("TEAMS_FINALIZE_RATIO", raising=False)
    assert _finalize_threshold(20) == 15
    monkeypatch.setenv("TEAMS_FINALIZE_RATIO", "0.5")
    assert _finalize_threshold(20) == 10
    monkeypatch.setenv("TEAMS_FINALIZE_RATIO", "valor-invalido")
    assert _finalize_threshold(20) == 15


def test_team_llm_token_ceiling_configurable(monkeypatch):
    monkeypatch.setattr(
        "src.teams.llm.LLMConfig.resolve_model",
        lambda selection: {
            "selection": selection,
            "slot": None,
            "provider": "opencode",
            "model": "deepseek-v4.1-flash",
            "effective_model": "openai/deepseek-v4.1-flash",
            "params": {},
        },
    )
    llm = TeamLLM(model="opencode:deepseek-v4.1-flash", max_tokens=1000, max_token_ceiling=3000)
    assert llm.max_token_ceiling == 3000
    assert llm._escalate(1000, 1) == 1500
    assert llm._escalate(3000, 1) == 3000

    monkeypatch.setenv("TEAMS_MAX_TOKEN_CEILING", "12000")
    llm2 = TeamLLM(model="opencode:deepseek-v4.1-flash", max_tokens=4000)
    assert llm2.max_token_ceiling == 12000


# ============================================================
# 2) Gate de pruebas configurable + aislamiento pytest
# ============================================================
def test_pytest_no_hereda_pyproject_del_padre(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\ntestpaths = [\"tests\"]\n", encoding="utf-8"
    )
    ws = Workspace(str(tmp_path / "proyecto"))
    (ws.root / "codigo" / "tests").mkdir(parents=True)
    (ws.root / "codigo" / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert 1 + 1 == 2\n", encoding="utf-8"
    )

    result = json.loads(tool_run_tests(ws, {}))

    assert result["exit_code"] == 0, result.get("tail")
    assert result["passed"] == 1
    assert result["collected"] >= 1
    assert (ws.root / ".teams_pytest.ini").is_file()


def test_gate_tests_usa_test_command_configurable(tmp_path):
    ws = Workspace(str(tmp_path / "proyecto"))
    ws.ensure()
    py = sys.executable.replace("\\", "/")

    (ws.root / "fake_vitest.py").write_text("print('Tests  3 passed (3)')\n", encoding="utf-8")
    res = orchestrator._gate_tests(ws, {"test_command": f'"{py}" fake_vitest.py'})
    assert res["passed"] == 3 and res["collected"] == 3

    (ws.root / "generico.py").write_text("print('ok')\n", encoding="utf-8")
    res2 = orchestrator._gate_tests(ws, {"test_command": f'"{py}" generico.py'})
    assert res2["exit_code"] == 0 and res2["passed"] == 1 and res2["collected"] == 1

    (ws.root / "falla.py").write_text("import sys\nsys.exit(1)\n", encoding="utf-8")
    with pytest.raises(orchestrator.GateError):
        orchestrator._gate_tests(ws, {"test_command": f'"{py}" falla.py'})


# ============================================================
# 3) Persistencia: retry, migración, feedback
# ============================================================
def test_retry_run_fallido_reanuda_sin_repetir_fases(tmp_path, monkeypatch):
    scripts = _base_scripts()
    scripts["Ingeniero QA"] = [
        ([("write_file", {"path": "codigo/tests/test_app.py", "content": TEST_BAD})], "qa falla")
    ]
    _use_scripts(monkeypatch, scripts)
    project = tmp_path / "proyecto_retry"
    run_id = state.create_run("Retry", "Proyecto con fallo en QA y reintento.", str(project), {"max_cycles": 1})

    orchestrator.run_team(run_id)
    run = state.get_run(run_id)
    assert run["status"] == "failed"
    assert run["feedback"]  # el error del gate quedó persistido
    tasks_before = state.list_tasks(run_id)
    counts_before = {p: sum(1 for t in tasks_before if t["phase"] == p) for p in PHASES_NAMES}

    # Corregimos el guion de QA para que ahora las pruebas pasen
    scripts["Ingeniero QA"] = _base_scripts()["Ingeniero QA"]
    ScriptedLLM.seen.clear()

    updated = state.reset_run_for_retry(run_id)
    assert updated is not None
    assert updated["status"] == "created"
    assert updated["error"] is None
    assert updated["cycle"] == 0
    assert updated["retry_count"] == 1

    orchestrator.run_team(run_id)
    run = state.get_run(run_id)
    assert run["status"] == "completed", run.get("error")
    tasks_after = state.list_tasks(run_id)
    counts_after = {p: sum(1 for t in tasks_after if t["phase"] == p) for p in PHASES_NAMES}
    for phase in ("plan", "requisitos", "arquitectura", "implementacion"):
        assert counts_after[phase] == counts_before[phase], f"no debe repetir {phase}"
    assert counts_after["qa"] == counts_before["qa"] + 1
    assert any(e["topic"] == "run.retry" for e in state.list_events(run_id))


def test_migracion_ligera_sqlite(tmp_path, monkeypatch):
    db = tmp_path / "legacy.db"
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE team_runs (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, goal TEXT NOT NULL,
            workspace TEXT NOT NULL, config TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'created', phase TEXT,
            phase_index INTEGER NOT NULL DEFAULT 0, cycle INTEGER NOT NULL DEFAULT 0,
            pause_requested INTEGER NOT NULL DEFAULT 0, error TEXT,
            started_at TEXT, updated_at TEXT, finished_at TEXT
        );
        INSERT INTO team_runs (id, name, goal, workspace) VALUES ('run-x', 'n', 'g', 'w');
        """
    )
    con.commit()
    con.close()

    monkeypatch.setenv("TEAMS_DB", str(db))
    state.init_db()

    con = sqlite3.connect(db)
    cols = {r[1] for r in con.execute("PRAGMA table_info(team_runs)")}
    con.close()
    assert {"feedback", "retry_count"} <= cols
    state.update_run("run-x", feedback="error previo")
    run = state.get_run("run-x")
    assert run["feedback"] == "error previo"
    assert int(run["retry_count"] or 0) == 0


PHASES_NAMES = [p["phase"] for p in PHASES]


# ============================================================
# 4) Rendimiento / contexto por fase / reutilización de tests
# ============================================================
def test_contexto_por_fase(tmp_path):
    ws = Workspace(str(tmp_path / "proyecto"))
    ws.ensure()
    (ws.root / "documentacion").mkdir()
    docs = {
        "00-plan.md": "PLAN_TOKEN",
        "01-requisitos.md": "REQ_TOKEN",
        "02-arquitectura.md": "ARCH_TOKEN",
        "02a-anexo-contratos.md": "ANEXO_TOKEN",
        "06-qa.md": "QA_TOKEN",
        "07-revision.md": "REV_TOKEN",
    }
    for name, content in docs.items():
        (ws.root / "documentacion" / name).write_text(content, encoding="utf-8")
    run = {"goal": "objetivo"}

    plan_ctx = orchestrator.build_context(run, ws, "plan")
    assert "PLAN_TOKEN" not in plan_ctx and "QA_TOKEN" not in plan_ctx

    impl_ctx = orchestrator.build_context(run, ws, "implementacion")
    assert "ANEXO_TOKEN" in impl_ctx and "ARCH_TOKEN" in impl_ctx and "QA_TOKEN" not in impl_ctx

    qa_ctx = orchestrator.build_context(run, ws, "qa")
    assert "REQ_TOKEN" in qa_ctx and "ANEXO_TOKEN" in qa_ctx and "PLAN_TOKEN" not in qa_ctx

    rev_ctx = orchestrator.build_context(run, ws, "revision")
    assert "REQ_TOKEN" in rev_ctx and "QA_TOKEN" in rev_ctx

    # Límite configurable de caracteres por documento
    ws2 = Workspace(str(tmp_path / "proyecto_trunc"))
    (ws2.root / "documentacion").mkdir(parents=True)
    (ws2.root / "documentacion" / "00-plan.md").write_text("A" * 800 + "TAIL_UNICO", encoding="utf-8")
    small = orchestrator.build_context(run, ws2, "requisitos", run_config={"context_doc_max_chars": 500})
    assert "A" * 400 in small and "TAIL_UNICO" not in small


def test_camino_feliz_reutiliza_tests_del_gate(tmp_path, monkeypatch):
    _use_scripts(monkeypatch, _base_scripts())
    calls = {"n": 0}
    real_tool = orchestrator.tool_run_tests

    def counting(ws, args):
        calls["n"] += 1
        return real_tool(ws, args)

    monkeypatch.setattr(orchestrator, "tool_run_tests", counting)
    project = tmp_path / "proyecto_ok"
    run_id = state.create_run("Ok", "Proyecto feliz con caché de tests.", str(project))
    orchestrator.run_team(run_id)
    run = state.get_run(run_id)
    assert run["status"] == "completed", run.get("error")
    assert calls["n"] == 1  # solo el gate de QA; el chequeo final reutiliza
    events = state.list_events(run_id)
    final = [e for e in events if e["topic"] == "run.final_tests"]
    assert final and final[-1]["payload"].get("cached") is True


# ============================================================
# API: endpoint /retry
# ============================================================
def test_api_retry_endpoint(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from src.api.main import create_app
    from src.api.routes import teams as teams_routes

    state.init_db()
    app = create_app()

    def _noop_run(run_id: str) -> None:
        state.update_run(run_id, status="completed", phase="done", finished_at=state.utc_now())

    monkeypatch.setattr(teams_routes, "run_team", _noop_run)
    client = TestClient(app)

    resp = client.post(
        "/teams/runs",
        json={"name": "RetryApi", "goal": "Probar endpoint retry de equipos.", "workspace": str(tmp_path / "ws_retry")},
    )
    assert resp.status_code == 201, resp.text
    run_id = resp.json()["id"]

    # Un run creado (no fallido/pausado) no se puede reintentar
    assert client.post(f"/teams/runs/{run_id}/retry").status_code == 409

    state.update_run(run_id, status="failed", error="fallo simulado", phase="qa", phase_index=4, cycle=2)
    r = client.post(f"/teams/runs/{run_id}/retry", json={"from_phase": "qa"})
    assert r.status_code == 200, r.text

    for _ in range(50):
        if state.get_run(run_id)["status"] == "completed":
            break
        time.sleep(0.05)
    run = state.get_run(run_id)
    assert run["status"] == "completed", run.get("error")
    assert run["retry_count"] == 1
    assert run["error"] is None
    topics = [e["topic"] for e in state.list_events(run_id)]
    assert "run.retry" in topics
    assert client.post(f"/teams/runs/{run_id}/retry").status_code == 409

    # Fase desconocida -> 400
    run2 = client.post(
        "/teams/runs",
        json={"name": "RetryApi2", "goal": "Probar fase inválida en retry.", "workspace": str(tmp_path / "ws_retry2")},
    ).json()["id"]
    state.update_run(run2, status="failed", error="x")
    assert client.post(f"/teams/runs/{run2}/retry", json={"from_phase": "noexiste"}).status_code == 400