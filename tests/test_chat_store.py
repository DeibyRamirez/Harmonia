"""Pruebas del almacén SQLite de conversaciones por agente."""
from __future__ import annotations

import json
from pathlib import Path

from src.core import chat_store


def _configure(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(chat_store, "CHATS_DIR", tmp_path / "chats")
    monkeypatch.setattr(chat_store, "CHAT_DB_PATH", tmp_path / "chat_memory.db")
    chat_store._initialized.clear()


def test_per_agent_isolation_and_clear(tmp_path, monkeypatch) -> None:
    _configure(tmp_path, monkeypatch)
    chat_store.append_message("custom:uno", "user", "hola uno")
    chat_store.append_message("custom:dos", "user", "hola dos")
    assert [m["content"] for m in chat_store.get_messages("custom:uno")] == ["hola uno"]
    assert [m["content"] for m in chat_store.get_messages("custom:dos")] == ["hola dos"]
    assert chat_store.clear_messages("custom:uno") is True
    assert chat_store.get_messages("custom:uno") == []
    assert chat_store.get_messages("custom:dos")[0]["content"] == "hola dos"


def test_delete_messages_after_keeps_previous(tmp_path, monkeypatch) -> None:
    _configure(tmp_path, monkeypatch)
    chat_store.append_message("custom:demo", "user", "uno")
    chat_store.append_message("custom:demo", "assistant", "dos")
    last_ok = chat_store.get_last_message_id("custom:demo")
    chat_store.append_message("custom:demo", "user", "prompt huérfano")
    assert chat_store.delete_messages_after("custom:demo", last_ok) == 1
    assert [m["content"] for m in chat_store.get_messages("custom:demo")] == [
        "uno",
        "dos",
    ]


def test_legacy_json_migration_once(tmp_path, monkeypatch) -> None:
    _configure(tmp_path, monkeypatch)
    chats = tmp_path / "chats"
    chats.mkdir()
    payload = {
        "agent_id": "custom:demo",
        "messages": [
            {"role": "user", "content": "anterior", "timestamp": "2026-01-01T00:00:00Z"},
            {
                "role": "assistant",
                "content": "respuesta",
                "timestamp": "2026-01-01T00:00:01Z",
                "model": "fast",
            },
        ],
    }
    (chats / "custom_demo.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    messages = chat_store.get_messages("custom:demo")
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["model"] == "fast"

    # Una segunda inicialización no duplica los mensajes.
    chat_store._initialized.clear()
    assert len(chat_store.get_messages("custom:demo")) == 2


def test_summary_fallback_is_stored(tmp_path, monkeypatch) -> None:
    from src.agents import custom_agents

    _configure(tmp_path, monkeypatch)
    for i in range(12):
        chat_store.append_message("builtin:tester", "user", f"tema importante {i}")

    def fail(*args, **kwargs):
        raise RuntimeError("sin LLM")

    monkeypatch.setattr(custom_agents, "_call_llm", fail)
    summary = custom_agents.summarize_conversation("builtin:tester")
    assert summary
    assert chat_store.get_summary("builtin:tester") == summary


def test_chat_completion_includes_agent_summary(tmp_path, monkeypatch) -> None:
    from src.agents import custom_agents

    _configure(tmp_path, monkeypatch)
    chat_store.set_summary("builtin:tester", "- prefiere respuestas breves", 1)
    captured = {}

    def fake_completion(messages, params, temperature, max_tokens, timeout=300):
        captured["messages"] = messages
        return {
            "text": "ok",
            "content_blocks": [],
            "finish_reason": "stop",
            "usage": None,
        }

    monkeypatch.setattr(custom_agents, "_completion_text", fake_completion)
    result = custom_agents.chat_completion(
        "builtin:tester", [{"role": "user", "content": "hola"}], "fast"
    )
    assert result["reply"] == "ok"
    assert "- prefiere respuestas breves" in captured["messages"][0]["content"]


def test_local_ollama_clamps_tokens_and_timeout(tmp_path, monkeypatch) -> None:
    from src.agents import custom_agents

    _configure(tmp_path, monkeypatch)
    captured = {}

    def fake_completion(messages, params, temperature, max_tokens, timeout=300):
        captured.update(max_tokens=max_tokens, timeout=timeout)
        return {
            "text": "ok",
            "content_blocks": [],
            "finish_reason": "stop",
            "usage": None,
        }

    monkeypatch.setattr(custom_agents, "_completion_text", fake_completion)
    monkeypatch.setattr(
        custom_agents.LLMConfig,
        "resolve_model",
        lambda *args, **kwargs: {
            "provider": "ollama",
            "params": {},
            "effective_model": "ollama/llama3.2:3b",
            "selection": "slot:reasoning",
            "timeout": 300,
        },
    )
    custom_agents.chat_completion(
        "builtin:tester", [{"role": "user", "content": "hola"}], "reasoning",
        max_tokens=2500,
    )
    assert captured == {"max_tokens": 900, "timeout": 900}


def test_cloud_uses_profile_timeout(tmp_path, monkeypatch) -> None:
    from src.agents import custom_agents

    _configure(tmp_path, monkeypatch)
    captured = {}

    def fake_completion(messages, params, temperature, max_tokens, timeout=300):
        captured.update(max_tokens=max_tokens, timeout=timeout)
        return {
            "text": "ok",
            "content_blocks": [],
            "finish_reason": "stop",
            "usage": None,
        }

    monkeypatch.setattr(custom_agents, "_completion_text", fake_completion)
    monkeypatch.setattr(
        custom_agents.LLMConfig,
        "resolve_model",
        lambda *args, **kwargs: {
            "provider": "opencode",
            "params": {},
            "effective_model": "openai/deepseek-v4.1-flash",
            "selection": "slot:reasoning",
            "timeout": 180,
        },
    )
    custom_agents.chat_completion(
        "builtin:tester", [{"role": "user", "content": "hola"}], "reasoning",
        max_tokens=2500,
    )
    assert captured == {"max_tokens": 2500, "timeout": 180}


def test_summary_threshold_and_persistence(tmp_path, monkeypatch) -> None:
    _configure(tmp_path, monkeypatch)
    for i in range(chat_store.SUMMARY_MIN_MESSAGES):
        chat_store.append_message("builtin:tester", "user", f"mensaje {i}")
    assert chat_store.needs_summary("builtin:tester") is True
    last_id = chat_store.get_last_message_id("builtin:tester")
    chat_store.set_summary("builtin:tester", "- resumen de prueba", last_id)
    assert chat_store.get_summary("builtin:tester") == "- resumen de prueba"
    assert chat_store.needs_summary("builtin:tester") is False
