"""Tests para el parche de compatibilidad CrewAI + modelos Ollama pequeños."""
import pytest

from src.core.crewai_compat import _parse_action_input, apply_crewai_compat_patches


class TestParseActionInput:
    """El parser debe aceptar múltiples formatos de Action Input."""

    def test_plain_json(self):
        raw = '{"query": "SELECT * FROM users", "params": null, "db_path": null}'
        result = _parse_action_input(raw)
        assert result == {"query": "SELECT * FROM users", "params": None, "db_path": None}

    def test_quoted_json_string(self):
        """llama3.2:3b envuelve el JSON en comillas (double-encoded)."""
        raw = '"{\\"query\\": \\"SELECT * FROM users\\"}"'
        result = _parse_action_input(raw)
        assert result == {"query": "SELECT * FROM users"}

    def test_escaped_quotes_json(self):
        """JSON con comillas escapadas sin envoltura."""
        raw = '{\\"query\\": \\"SELECT 1\\"}'
        result = _parse_action_input(raw)
        assert result == {"query": "SELECT 1"}

    def test_python_literal_dict(self):
        raw = "{'query': 'SELECT 1'}"
        result = _parse_action_input(raw)
        assert result == {"query": "SELECT 1"}

    def test_key_value_fallback_returns_none(self):
        """Formato key: value sin llaves lo maneja el fallback original."""
        raw = "query: SELECT * FROM users"
        assert _parse_action_input(raw) is None

    def test_empty_returns_none(self):
        assert _parse_action_input("") is None
        assert _parse_action_input(None) is None

    def test_apply_patches_idempotent(self):
        apply_crewai_compat_patches()
        apply_crewai_compat_patches()  # no debe fallar

        from crewai.tools.tool_usage import ToolUsage
        # El método parcheado acepta raise_error como kwarg
        assert hasattr(ToolUsage, "_original_tool_calling")

    def test_invoke_loop_hard_limit_forces_finish(self):
        """Tras N intentos, el loop ReAct debe devolver AgentFinish (no infinito)."""
        apply_crewai_compat_patches()

        from crewai.agents.crew_agent_executor import CrewAgentExecutor
        from crewai.agents.parser import AgentFinish

        class FakeAgent:
            max_iter = 5
            role = "Test Agent"

        class FakeExecutor:
            agent = FakeAgent()
            _compat_invocations = 99

        result = CrewAgentExecutor._invoke_loop(FakeExecutor(), None)
        assert isinstance(result, AgentFinish)
        assert "intentos" in result.text.lower()
