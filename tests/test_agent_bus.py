"""Tests de llamadas directas entre agentes (@menciones)."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.agents import agent_bus
from src.api.main import create_app


CUSTOM_AGENTS = [
    {
        "id": "custom:analista-datos",
        "agent_id": "analista-datos",
        "name": "Analista de Datos",
        "role": "Analista",
    },
    {
        "id": "custom:redactor",
        "agent_id": "redactor",
        "name": "Redactor de Actas",
        "role": "Redactor",
    },
]


class TestResolveMentions:
    def test_requested_ids(self, monkeypatch):
        monkeypatch.setattr(agent_bus, "list_custom_agents", lambda: CUSTOM_AGENTS)
        result = agent_bus.resolve_mentions(
            "hola",
            ["custom:analista-datos", "builtin:investigador"],
            exclude_id="builtin:investigador",
        )
        assert [item["id"] for item in result] == ["custom:analista-datos"]

    def test_manual_aliases_prefers_longest_name(self, monkeypatch):
        monkeypatch.setattr(agent_bus, "list_custom_agents", lambda: CUSTOM_AGENTS)
        result = agent_bus.resolve_mentions(
            "@Analista de Datos revisa esto y luego @Redactor de Actas redacta"
        )
        ids = [item["id"] for item in result]
        assert "custom:analista-datos" in ids
        assert "custom:redactor" in ids

    def test_slug_alias(self, monkeypatch):
        monkeypatch.setattr(agent_bus, "list_custom_agents", lambda: CUSTOM_AGENTS)
        result = agent_bus.resolve_mentions("@analista-datos revisa")
        assert [item["id"] for item in result] == ["custom:analista-datos"]


class TestCallAgentDirect:
    def test_context_and_persistence(self, monkeypatch):
        calls = {}

        def fake_system_prompt(agent_id):
            if agent_id == "custom:origen":
                return {"name": "Origen", "role": "Jefe", "system": "origen"}
            return {"name": "Destino", "role": "Analista", "system": "destino"}

        def fake_completion(agent_id, messages, **kwargs):
            calls["agent_id"] = agent_id
            calls["messages"] = messages
            return {
                "reply": "respuesta directa",
                "model": "fake-model",
                "model_selection": "fast",
                "duration_seconds": 1.2,
            }

        appended = []
        published = []

        monkeypatch.setattr(agent_bus, "system_prompt_for", fake_system_prompt)
        monkeypatch.setattr(agent_bus, "chat_completion", fake_completion)
        monkeypatch.setattr(
            agent_bus, "get_messages", lambda agent_id: [{"role": "assistant", "content": "previo"}]
        )
        monkeypatch.setattr(
            agent_bus,
            "append_message",
            lambda agent_id, role, content, meta=None: appended.append(
                (agent_id, role, content, meta or {})
            ),
        )
        monkeypatch.setattr(agent_bus, "get_last_message_id", lambda agent_id: 7)
        monkeypatch.setattr(agent_bus, "delete_messages_after", lambda *args: 0)
        monkeypatch.setattr(
            agent_bus,
            "record_activity",
            lambda *args, **kwargs: {"updated": True, "due_for_learning": False},
        )
        monkeypatch.setattr(
            agent_bus.message_bus,
            "publish_sync",
            lambda topic, payload, **kwargs: published.append((topic, payload)),
        )

        result = agent_bus.call_agent_direct(
            "custom:origen",
            "custom:destino",
            "necesito un análisis",
            [
                {"role": "user", "content": "Hablemos del informe"},
                {
                    "role": "assistant",
                    "content": "El informe tiene riesgos",
                    "agent_name": "Origen",
                },
                {
                    "role": "assistant",
                    "content": "No se pudo completar la llamada directa con X: timeout",
                    "agent_name": "Origen",
                    "direct_call": True,
                },
            ],
            model="fast",
            temperature=0.2,
            max_tokens=900,
        )

        assert result["reply"] == "respuesta directa"
        assert calls["agent_id"] == "custom:destino"
        prompt = calls["messages"][-1]["content"]
        assert "Llamada directa de Origen" in prompt
        assert "No necesitas ni puedes llamar a otros agentes" in prompt
        assert "Hablemos del informe" in prompt
        assert "El informe tiene riesgos" in prompt
        assert "necesito un análisis" in prompt
        assert "No se pudo completar la llamada directa" not in prompt
        assert calls["messages"][0]["content"] == "previo"

        assert appended[0][0] == "custom:destino"
        assert appended[0][1] == "user"
        assert appended[1][1] == "assistant"
        assert appended[1][3]["direct_call"] is True
        assert [topic for topic, _ in published] == [
            agent_bus.Topics.AGENT_CALL_STARTED,
            agent_bus.Topics.AGENT_CALL_COMPLETED,
        ]


    def test_failure_removes_orphan_prompt(self, monkeypatch):
        deleted = []

        def fake_system_prompt(agent_id):
            return {"name": "Origen" if agent_id == "custom:origen" else "Destino",
                    "role": "Jefe", "system": "x"}

        def fail_completion(*args, **kwargs):
            raise TimeoutError("litellm.Timeout: Read timed out")

        monkeypatch.setattr(agent_bus, "system_prompt_for", fake_system_prompt)
        monkeypatch.setattr(agent_bus, "chat_completion", fail_completion)
        monkeypatch.setattr(agent_bus, "get_messages", lambda agent_id: [])
        monkeypatch.setattr(agent_bus, "append_message", lambda *args, **kwargs: None)
        monkeypatch.setattr(agent_bus, "get_last_message_id", lambda agent_id: 42)
        monkeypatch.setattr(
            agent_bus,
            "delete_messages_after",
            lambda agent_id, message_id: deleted.append((agent_id, message_id)) or 1,
        )
        monkeypatch.setattr(
            agent_bus.message_bus, "publish_sync", lambda *args, **kwargs: None
        )

        with pytest.raises(TimeoutError):
            agent_bus.call_agent_direct(
                "custom:origen", "custom:destino", "hola", []
            )

        assert deleted == [("custom:destino", 42)]


class TestChatMentionsAPI:
    def test_chat_returns_direct_replies(self, monkeypatch):
        appended = []
        history = [
            {"role": "user", "content": "mensaje"},
            {"role": "assistant", "content": "respuesta principal"},
        ]

        monkeypatch.setattr(
            "src.api.routes.chat.chat_completion",
            lambda *args, **kwargs: {
                "reply": "respuesta principal",
                "model": "fake-model",
                "model_selection": "fast",
                "duration_seconds": 0.5,
            },
        )
        monkeypatch.setattr(
            "src.api.routes.chat.append_message",
            lambda *args, **kwargs: appended.append((args, kwargs)),
        )
        monkeypatch.setattr(
            "src.api.routes.chat.get_messages", lambda agent_id: history
        )
        monkeypatch.setattr(
            "src.api.routes.chat.record_activity",
            lambda *args, **kwargs: {"updated": True, "due_for_learning": False},
        )
        monkeypatch.setattr(
            "src.api.routes.chat.call_agent_direct",
            lambda *args, **kwargs: {
                "agent_id": "builtin:investigador",
                "agent_name": "Investigador Técnico Senior",
                "reply": "aporte del investigador",
                "model": "fake-model",
                "duration_seconds": 0.8,
                "call_id": "call-test",
                "due_for_learning": False,
            },
        )

        with TestClient(create_app()) as client:
            response = client.post(
                "/agents/chat",
                json={
                    "agent_id": "builtin:arquitecto",
                    "message": "@Investigador revisa esto",
                    "mentions": ["builtin:investigador"],
                },
            )
            assert response.status_code == 200
            body = response.json()
            assert body["reply"] == "aporte del investigador"
            assert body["direct_replies"][0]["agent_id"] == "builtin:investigador"
            assert body["direct_replies"][0]["reply"] == "aporte del investigador"
            assert any(
                args[1] == "assistant" for args, _ in appended if len(args) > 1
            )
