"""Tests de agentes personalizados (.md), chat y persistencia de conversaciones."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.agents import custom_agents
from src.core import chat_store
from src.api import main as api_main
from src.api.routes import chat as chat_routes


AGENT_MD = """---
name: soporte-tecnico
role: Especialista en Soporte Técnico
model: fast
tools: []
tags: [soporte, ayuda]
version: "1.0"
---

# Goal
Resolver dudas técnicas de forma clara y rápida.

# Backstory
Eres un especialista con años de experiencia atendiendo usuarios.

# Operating Instructions
- Escucha el problema antes de responder.
- Propón pasos concretos y verificables.
"""


@pytest.fixture()
def workdir(tmp_path, monkeypatch):
    agents_dir = tmp_path / "agents_custom"
    chats_dir = tmp_path / "chats"
    chat_db = tmp_path / "chat_memory.db"
    monkeypatch.setattr(custom_agents, "AGENTS_DIR", agents_dir)
    monkeypatch.setattr(chat_store, "CHATS_DIR", chats_dir)
    monkeypatch.setattr(chat_store, "CHAT_DB_PATH", chat_db)
    chat_store._initialized.clear()
    return {"agents": agents_dir, "chats": chats_dir, "chat_db": chat_db}


@pytest.fixture()
def client(workdir):
    with TestClient(api_main.create_app()) as c:
        yield c


# ============================================
# Markdown / store en disco
# ============================================
class TestMarkdownAgent:
    def test_parse_md_frontmatter(self):
        parsed = custom_agents.parse_md(AGENT_MD)
        assert parsed["meta"]["name"] == "soporte-tecnico"
        assert parsed["meta"]["role"] == "Especialista en Soporte Técnico"
        assert parsed["meta"]["model"] == "fast"
        assert parsed["meta"]["tags"] == ["soporte", "ayuda"]
        assert "# Goal" in parsed["body"]

    def test_parse_md_rejects_missing_frontmatter(self):
        with pytest.raises(ValueError, match="frontmatter"):
            custom_agents.parse_md("# Solo un título\n\nSin metadata")

    def test_build_md_roundtrip(self):
        parsed = custom_agents.parse_md(AGENT_MD)
        rebuilt = custom_agents.build_md(parsed["meta"], parsed["body"])
        again = custom_agents.parse_md(rebuilt)
        assert again["meta"] == parsed["meta"]
        assert again["body"] == parsed["body"]

    def test_slugify(self):
        assert custom_agents.slugify("Analista de Datos / Senior") == "analista-de-datos-senior"
        assert custom_agents.slugify("") == "agente"


class TestCustomAgentStore:
    def test_create_fallback_without_ai(self, workdir):
        data = custom_agents.create_custom_agent(
            "Analista de Datos",
            "Experto en SQL, métricas y dashboards.",
            use_ai=False,
        )
        assert data["id"] == "custom:analista-de-datos"
        assert data["name"] == "Analista de Datos"
        assert data["role"] == "Analista de Datos"
        assert data["model"] == "reasoning"
        assert "# Goal" in data["body"]
        assert "# Operating Instructions" in data["body"]
        assert (workdir["agents"] / "analista-de-datos.md").is_file()
        assert data["md"].startswith("---")

    def test_unique_slug_on_duplicates(self, workdir):
        first = custom_agents.create_custom_agent("Bot", "contexto uno", use_ai=False)
        second = custom_agents.create_custom_agent("Bot", "contexto dos", use_ai=False)
        assert first["agent_id"] == "bot"
        assert second["agent_id"] == "bot-2"

    def test_fallback_respects_selected_model(self, workdir):
        data = custom_agents.create_custom_agent(
            "Rápido", "responde rápido", model_key="fast", use_ai=False
        )
        assert data["model"] == "fast"
        assert data["name"] == "Rápido"

    def test_list_get_update_delete(self, workdir):
        custom_agents.create_custom_agent("Soporte", "ayuda técnica", use_ai=False)

        agents = custom_agents.list_custom_agents()
        assert [a["agent_id"] for a in agents] == ["soporte"]

        detail = custom_agents.get_custom_agent("soporte")
        assert detail and detail["md"]

        updated_md = AGENT_MD.replace("soporte-tecnico", "soporte")
        saved = custom_agents.save_custom_agent("soporte", updated_md)
        assert saved["role"] == "Especialista en Soporte Técnico"

        assert custom_agents.delete_custom_agent("soporte") is True
        assert custom_agents.get_custom_agent("soporte") is None
        assert custom_agents.delete_custom_agent("soporte") is False

    def test_system_prompt_custom_and_builtin(self, workdir):
        custom_agents.create_custom_agent("Soporte", "ayuda técnica", use_ai=False)
        info = custom_agents.system_prompt_for("custom:soporte")
        assert "Soporte" in info["system"]
        assert "Reglas de conversación" in info["system"]

        builtin = custom_agents.system_prompt_for("builtin:investigador")
        assert builtin["role"]
        assert "Goal" in builtin["system"]

        with pytest.raises(ValueError):
            custom_agents.system_prompt_for("custom:no-existe")


class TestCustomCrewIntegration:
    def test_build_agent_from_md(self, workdir):
        custom_agents.create_custom_agent(
            "Soporte", "ayuda técnica", model_key="fast", use_ai=False
        )
        agent = custom_agents.build_custom_crew_agent(
            "custom:soporte", tools=[], verbose=False
        )
        assert agent.role == "Soporte"
        assert "ayuda técnica" in agent.goal
        assert len(agent.tools) == 0

        task = custom_agents.build_custom_crew_task(agent, "Responde una duda")
        assert task.description == "Responde una duda"
        assert task.agent is agent

    def test_pipeline_validation_custom_agent(self, workdir):
        from src.crews.flujo_principal import validate_pipeline_config

        custom_agents.create_custom_agent("Soporte", "ayuda", use_ai=False)

        validate_pipeline_config("standard", None)
        validate_pipeline_config(
            "custom_agent", {"custom_agent_id": "custom:soporte"}
        )

        with pytest.raises(ValueError, match="custom_agent_id"):
            validate_pipeline_config("custom_agent", {})
        with pytest.raises(ValueError, match="no encontrado"):
            validate_pipeline_config(
                "custom_agent", {"custom_agent_id": "custom:no-existe"}
            )
        with pytest.raises(ValueError, match="no existe"):
            validate_pipeline_config("inventado", None)

    def test_pool_rejects_invalid_custom_agent(self, client):
        r = client.post(
            "/pool/submit",
            json={"tema": "x", "pipeline": "custom_agent", "config": {}},
        )
        assert r.status_code == 400
        assert "custom_agent_id" in r.json()["detail"]

        r = client.post(
            "/pool/submit",
            json={
                "tema": "x",
                "pipeline": "custom_agent",
                "config": {"custom_agent_id": "custom:no-existe"},
            },
        )
        assert r.status_code == 400
        assert "no encontrado" in r.json()["detail"]


class TestLivingProfile:
    def test_create_includes_living_sections(self, workdir):
        data = custom_agents.create_custom_agent(
            "Soporte", "ayuda técnica", use_ai=False
        )
        assert "# Capacidades y conexiones" in data["body"]
        assert "# Flujo de trabajo" in data["body"]
        assert "# Conocimiento" in data["body"]
        assert "# Bitácora" in data["body"]
        assert "auto_learn: true" in data["md"]

    def test_record_activity_updates_md(self, workdir):
        custom_agents.create_custom_agent("Soporte", "ayuda técnica", use_ai=False)

        result = custom_agents.record_activity(
            "custom:soporte",
            "chat",
            "¿Cómo reinicio el servicio?",
            "Ejecuta `python main.py api`.",
            model="fast",
            duration_seconds=1.5,
        )
        assert result["updated"] is True
        assert result["interactions"] == 1
        assert result["due_for_learning"] is False

        data = custom_agents.get_custom_agent("soporte")
        assert data["interactions"] == 1
        assert data["tasks_completed"] == 1
        assert data["last_channel"] == "chat"
        assert "interactions: 1" in data["md"]
        assert "¿Cómo reinicio el servicio?" in data["body"]
        assert "# Bitácora" in data["body"]

    def test_activity_due_every_five_and_log_is_trimmed(self, workdir):
        custom_agents.create_custom_agent("Soporte", "ayuda técnica", use_ai=False)

        last = {}
        for i in range(15):
            last = custom_agents.record_activity(
                "custom:soporte", "chat", f"pregunta {i}", f"respuesta {i}"
            )

        assert last["interactions"] == 15
        assert last["due_for_learning"] is True
        data = custom_agents.get_custom_agent("soporte")
        log = custom_agents.get_section(
            data["body"], custom_agents.SECTION_LOG
        )
        lines = [line for line in log.splitlines() if line.startswith("- ")]
        assert len(lines) == custom_agents.MAX_LOG_ENTRIES
        assert "pregunta 14" in log

    def test_consolidate_merges_knowledge(self, workdir, monkeypatch):
        custom_agents.create_custom_agent("Soporte", "ayuda técnica", use_ai=False)
        custom_agents.record_activity(
            "custom:soporte", "chat", "prefiero respuestas breves", "ok"
        )

        monkeypatch.setattr(
            custom_agents,
            "_call_llm",
            lambda *args, **kwargs: (
                "- Prefiere respuestas breves\n"
                "- Trabaja en español\n"
                "- Usa ejemplos concretos"
            ),
        )

        data = custom_agents.consolidate_agent("custom:soporte", "fast")
        assert "- Prefiere respuestas breves" in data["body"]
        assert "- Trabaja en español" in data["body"]
        assert data["knowledge_count"] == 3
        assert "knowledge_updated_at:" in data["md"]


class TestChatStore:
    def test_append_get_clear(self, workdir):
        chat_store.append_message("custom:demo", "user", "hola")
        chat_store.append_message("custom:demo", "assistant", "¡Hola!")
        messages = chat_store.get_messages("custom:demo")
        assert [m["role"] for m in messages] == ["user", "assistant"]
        assert messages[0]["content"] == "hola"
        assert messages[0]["timestamp"]

        assert chat_store.clear_messages("custom:demo") is True
        assert chat_store.get_messages("custom:demo") == []
        assert chat_store.clear_messages("custom:demo") is False

    def test_max_messages_cap(self, workdir, monkeypatch):
        monkeypatch.setattr(chat_store, "MAX_MESSAGES", 5)
        for i in range(8):
            chat_store.append_message("custom:cap", "user", f"m{i}")
        messages = chat_store.get_messages("custom:cap")
        assert len(messages) == 5
        assert messages[-1]["content"] == "m7"


# ============================================
# API
# ============================================
class TestCustomAgentAPI:
    def test_create_list_get_update_delete(self, client):
        r = client.post(
            "/agents/custom",
            json={
                "name": "Soporte Técnico",
                "context": "Resuelve dudas de usuarios sobre la app.",
                "use_ai": False,
            },
        )
        assert r.status_code == 201, r.text
        created = r.json()
        assert created["id"] == "custom:soporte-tecnico"
        assert created["name"] == "Soporte Técnico"
        assert "# Goal" in created["md"]

        r = client.get("/agents/custom")
        assert r.status_code == 200
        assert [a["agent_id"] for a in r.json()] == ["soporte-tecnico"]

        r = client.get("/agents/custom/soporte-tecnico")
        assert r.status_code == 200
        assert r.json()["md"] == created["md"]

        updated_md = created["md"].replace("model: reasoning", "model: fast")
        r = client.put(
            "/agents/custom/soporte-tecnico",
            json={"md": updated_md},
        )
        assert r.status_code == 200, r.text
        assert r.json()["model"] == "fast"

        r = client.put(
            "/agents/custom/soporte-tecnico",
            json={"md": "# sin frontmatter válido para el agente"},
        )
        assert r.status_code == 400

        r = client.delete("/agents/custom/soporte-tecnico")
        assert r.status_code == 200
        assert client.get("/agents/custom/soporte-tecnico").status_code == 404

    def test_create_validates_input(self, client):
        r = client.post(
            "/agents/custom",
            json={"name": "X", "context": "contexto", "model": "inventado", "use_ai": False},
        )
        assert r.status_code == 400

    def test_chat_history_and_fake_completion(self, client, monkeypatch):
        client.post(
            "/agents/custom",
            json={"name": "Soporte", "context": "ayuda", "use_ai": False},
        )

        def fake_chat(agent_id, messages, model_override=None, temperature=0.5, max_tokens=900):
            assert messages[-1]["content"] == "hola"
            return {
                "reply": "¡Hola! ¿En qué te ayudo?",
                "model": "fast",
                "agent_id": agent_id,
                "duration_seconds": 0.4,
            }

        monkeypatch.setattr(chat_routes, "chat_completion", fake_chat)

        r = client.post(
            "/agents/chat",
            json={
                "agent_id": "custom:soporte",
                "message": "hola",
                "model": "fast",
            },
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["reply"] == "¡Hola! ¿En qué te ayudo?"
        assert data["activity_updated"] is True
        assert [m["role"] for m in data["messages"]] == ["user", "assistant"]

        detail = client.get("/agents/custom/soporte").json()
        assert detail["interactions"] == 1
        assert "interactions: 1" in detail["md"]
        assert "hola" in detail["body"]

        history = client.get("/agents/chat/custom:soporte").json()
        assert len(history) == 2
        assert history[1]["content"] == "¡Hola! ¿En qué te ayudo?"

        r = client.delete("/agents/chat/custom:soporte")
        assert r.status_code == 200
        assert client.get("/agents/chat/custom:soporte").json() == []

    def test_consolidate_endpoint(self, client, monkeypatch):
        client.post(
            "/agents/custom",
            json={"name": "Soporte", "context": "ayuda", "use_ai": False},
        )
        custom_agents.record_activity(
            "custom:soporte", "chat", "prefiero respuestas cortas", "ok"
        )
        monkeypatch.setattr(
            custom_agents,
            "_call_llm",
            lambda *args, **kwargs: (
                "- Prefiere respuestas cortas\n- Responde en español"
            ),
        )

        r = client.post("/agents/custom/soporte/consolidate", json={"model": "fast"})
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["knowledge_count"] == 2
        assert "- Prefiere respuestas cortas" in data["body"]

    def test_chat_unknown_agent_returns_404(self, client):
        r = client.post(
            "/agents/chat",
            json={"agent_id": "custom:no-existe", "message": "hola"},
        )
        assert r.status_code == 404
