"""Pruebas de chat ampliado (8192 tokens), watchdog de estancamiento,
monitor de progreso, endpoint de progreso y heartbeat de agentes de equipos.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from src.core import generation_monitor


def _chunk(content=None, reasoning=None, finish=None):
    delta = SimpleNamespace(content=content, reasoning_content=reasoning)
    choice = SimpleNamespace(delta=delta, finish_reason=finish)
    return SimpleNamespace(choices=[choice], usage=None)


@pytest.fixture(autouse=True)
def _clean_monitor():
    generation_monitor.clear()
    yield
    generation_monitor.clear()


def test_streaming_basico(monkeypatch):
    import litellm
    from src.agents import custom_agents

    calls = []

    def fake_completion(**kwargs):
        calls.append(kwargs)
        return iter(
            [
                _chunk(reasoning="pensando..."),
                _chunk(content="Hola "),
                _chunk(content="mundo", finish="stop"),
            ]
        )

    monkeypatch.setattr(litellm, "completion", fake_completion)
    res = custom_agents._completion_text(
        [{"role": "user", "content": "hola"}],
        {"model": "opencode/deepseek-v4.1-flash"},
        0.5,
        2500,
        timeout=10,
    )
    assert res["text"] == "Hola mundo"
    assert res["finish_reason"] == "stop"
    assert res["reasoning_chars"] == len("pensando...")
    assert calls and calls[0]["stream"] is True
    assert calls[0]["max_tokens"] == 2500
    assert "reasoning_effort" not in calls[0]


def test_reintento_escala_tokens_y_baja_esfuerzo(monkeypatch):
    import litellm
    from src.agents import custom_agents

    calls = []

    def fake_completion(**kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            return iter([_chunk(reasoning="x" * 100, finish="length")])
        return iter([_chunk(content="Documento completo", finish="stop")])

    monkeypatch.setattr(litellm, "completion", fake_completion)
    res = custom_agents._completion_text(
        [{"role": "user", "content": "escribe documento"}],
        {"model": "opencode/deepseek-v4.1-flash"},
        0.5,
        2500,
        timeout=10,
    )
    assert res["text"] == "Documento completo"
    assert [c["max_tokens"] for c in calls] == [2500, 5000]
    assert calls[0].get("reasoning_effort") is None
    assert calls[1].get("reasoning_effort") == "low"


def test_reintento_hasta_8192_y_error_final(monkeypatch):
    import litellm
    from src.agents import custom_agents

    calls = []

    def fake_completion(**kwargs):
        calls.append(kwargs)
        return iter([_chunk(reasoning="r" * 50, finish="length")])

    monkeypatch.setattr(litellm, "completion", fake_completion)
    with pytest.raises(RuntimeError, match="Muy detallada"):
        custom_agents._completion_text(
            [{"role": "user", "content": "escribe documento"}],
            {"model": "opencode/deepseek-v4.1-flash"},
            0.5,
            4096,
            timeout=10,
        )
    assert [c["max_tokens"] for c in calls] == [4096, 8192]


def test_reasoning_effort_no_soportado_se_reintenta_sin_el(monkeypatch):
    import litellm
    from src.agents import custom_agents

    calls = []

    def fake_completion(**kwargs):
        calls.append(kwargs)
        if kwargs.get("reasoning_effort"):
            raise ValueError("unsupported parameter: reasoning_effort")
        if len(calls) == 1:
            return iter([_chunk(reasoning="x" * 50, finish="length")])
        return iter([_chunk(content="ok", finish="stop")])

    monkeypatch.setattr(litellm, "completion", fake_completion)
    res = custom_agents._completion_text(
        [{"role": "user", "content": "hola"}],
        {"model": "opencode/deepseek-v4.1-flash"},
        0.5,
        4096,
        timeout=10,
    )
    assert res["text"] == "ok"
    assert [c["max_tokens"] for c in calls] == [4096, 8192, 8192]
    assert calls[1].get("reasoning_effort") == "low"
    assert "reasoning_effort" not in calls[2]


def test_stream_no_soportado_usa_llamada_clasica(monkeypatch):
    import litellm
    from src.agents import custom_agents

    calls = []
    non_stream = SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content="clásico", reasoning_content=None),
                finish_reason="stop",
            )
        ],
        usage=None,
    )

    def fake_completion(**kwargs):
        calls.append(kwargs)
        if kwargs.get("stream"):
            raise ValueError("streaming is not supported by this provider")
        return non_stream

    monkeypatch.setattr(litellm, "completion", fake_completion)
    res = custom_agents._completion_text(
        [{"role": "user", "content": "hola"}],
        {"model": "opencode/deepseek-v4.1-flash"},
        0.5,
        2500,
        timeout=10,
    )
    assert res["text"] == "clásico"
    assert len(calls) == 2
    assert calls[0].get("stream") is True
    assert calls[1].get("stream") is None


def test_stall_cancela_generacion(monkeypatch):
    import litellm
    from src.agents import custom_agents

    monkeypatch.setenv("HARMONIA_STALL_SECONDS", "0.15")

    def slow_stream():
        time.sleep(0.6)
        yield _chunk(content="tarde", finish="stop")

    monkeypatch.setattr(litellm, "completion", lambda **kwargs: slow_stream())
    started = time.monotonic()
    with generation_monitor.generation_context(
        "builtin:tester", model="test", max_attempts=3
    ):
        with pytest.raises(RuntimeError, match="cancelada"):
            custom_agents._completion_text(
                [{"role": "user", "content": "hola"}],
                {"model": "opencode/deepseek-v4.1-flash"},
                0.5,
                2500,
                timeout=10,
            )
    elapsed = time.monotonic() - started
    assert elapsed < 0.55
    snap = generation_monitor.snapshot("builtin:tester")
    assert snap["status"] == "stalled"
    assert snap["active"] is False


def test_chat_completion_reporta_progreso_y_termina(monkeypatch):
    import litellm
    from src.agents import custom_agents

    observed = {}

    def gen():
        yield _chunk(reasoning="pienso algo")
        deadline = time.time() + 1.0
        while time.time() < deadline:
            snap = generation_monitor.snapshot("builtin:tester")
            if snap["active"] and snap["reasoning_chars"] > 0:
                observed.update(snap)
                break
            time.sleep(0.01)
        yield _chunk(content="Respuesta final", finish="stop")

    monkeypatch.setattr(litellm, "completion", lambda **kwargs: gen())
    monkeypatch.setattr(
        custom_agents,
        "system_prompt_for",
        lambda agent_id: {
            "system": "Eres tester",
            "name": "Tester",
            "role": "QA",
            "model": "reasoning",
        },
    )
    monkeypatch.setattr(
        custom_agents.LLMConfig,
        "resolve_model",
        lambda selection: {
            "selection": "slot:reasoning",
            "slot": "reasoning",
            "provider": "opencode",
            "model": "deepseek-v4.1-flash",
            "effective_model": "openai/deepseek-v4.1-flash",
            "timeout": 10,
            "params": {},
        },
    )
    monkeypatch.setattr("src.core.chat_store.get_summary", lambda agent_id: None)

    result = custom_agents.chat_completion(
        "builtin:tester", [{"role": "user", "content": "hola"}], "reasoning", 0.5, 2500
    )
    assert result["reply"] == "Respuesta final"
    assert observed.get("active") is True
    assert observed.get("reasoning_chars", 0) > 0
    final = generation_monitor.snapshot("builtin:tester")
    assert final["active"] is False
    assert final["status"] == "done"


def test_api_chat_progress_y_max_tokens_8192():
    from fastapi.testclient import TestClient
    from pydantic import ValidationError

    from src.api.main import create_app
    from src.api.routes.chat import ChatRequest

    client = TestClient(create_app())
    resp = client.get("/agents/chat/progress/builtin:tester")
    assert resp.status_code == 200
    data = resp.json()
    assert data["active"] is False
    assert "elapsed_seconds" in data and "idle_seconds" in data

    req = ChatRequest(agent_id="builtin:tester", message="hola", max_tokens=8192)
    assert req.max_tokens == 8192
    with pytest.raises(ValidationError):
        ChatRequest(agent_id="builtin:tester", message="hola", max_tokens=9000)


def test_team_agent_emite_heartbeat(tmp_path, monkeypatch):
    from src.teams.agent import run_agent
    from src.teams.llm import LLMResponse
    from src.teams.roles import RoleSpec
    from src.teams.tools import Workspace

    monkeypatch.setenv("TEAMS_HEARTBEAT_SECONDS", "0.05")
    events = []

    class SlowLLM:
        def chat(self, messages, tools):
            time.sleep(0.22)
            return LLMResponse(text="listo", tool_calls=[], finish_reason="stop", usage={})

    role = RoleSpec(
        key="test",
        name="Test",
        objective="probar heartbeat",
        system_prompt="Eres test",
        tools=[],
        max_tool_calls=4,
    )
    ws = Workspace(str(tmp_path))
    result = run_agent(
        role,
        "tarea",
        "contexto",
        ws,
        SlowLLM(),
        on_event=lambda topic, payload: events.append((topic, payload)),
    )
    assert result.final == "listo"
    beats = [payload for topic, payload in events if topic == "agent.heartbeat"]
    assert beats, "debió emitir al menos un heartbeat"
    assert beats[0]["iteration"] == 1
    assert "elapsed_seconds" in beats[0]