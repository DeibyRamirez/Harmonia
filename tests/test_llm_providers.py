"""Tests de configuración multi-proveedor LLM (Ollama + cloud)."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import src.config.llm_providers as providers
from src.api.main import create_app
from src.config.llms import LLMConfig


@pytest.fixture()
def llm_env(tmp_path, monkeypatch):
    config_path = tmp_path / "llm_config.json"
    connections_path = tmp_path / "llm_connections.json"
    monkeypatch.setattr(providers, "CONFIG_PATH", config_path)
    monkeypatch.setattr(providers, "CONNECTIONS_PATH", connections_path)
    providers._cache = None
    providers._connections_cache = None
    LLMConfig.clear_cache()
    yield config_path
    providers._cache = None
    providers._connections_cache = None
    LLMConfig.clear_cache()


@pytest.fixture()
def client(llm_env):
    with TestClient(create_app()) as c:
        yield c


class TestProviderConfig:
    def test_defaults_are_ollama(self, llm_env):
        config = providers.get_public_config()
        for slot in ("fast", "reasoning", "code", "embedding"):
            assert config["profiles"][slot]["provider"] == "ollama"
            assert config["profiles"][slot]["effective_model"].startswith("ollama/")
            assert config["profiles"][slot]["api_key_set"] is False

        ids = {p["id"] for p in config["providers"]}
        assert {"ollama", "openai", "anthropic", "nvidia", "opencode", "custom"} <= ids

    def test_save_cloud_profile_builds_llm(self, llm_env):
        providers.save_config(
            {
                "profiles": {
                    "fast": {
                        "provider": "openai",
                        "model": "gpt-4o-mini",
                        "api_key": "sk-secret-1234",
                    }
                }
            }
        )

        config = providers.get_public_config()
        profile = config["profiles"]["fast"]
        assert profile["provider"] == "openai"
        assert profile["effective_model"] == "openai/gpt-4o-mini"
        assert profile["api_key_set"] is True
        assert profile["api_key_hint"].endswith("1234")
        assert "sk-secret-1234" not in json.dumps(config)
        assert json.loads(llm_env.read_text(encoding="utf-8"))["profiles"]["fast"][
            "api_key"
        ] == "sk-secret-1234"

        LLMConfig.clear_cache()
        llm = LLMConfig.get_llm("fast")
        assert llm.model == "openai/gpt-4o-mini"
        assert llm.api_key == "sk-secret-1234"
        assert llm.base_url == "https://api.openai.com/v1"

    def test_keeps_and_clears_existing_key(self, llm_env):
        providers.save_config(
            {
                "profiles": {
                    "reasoning": {
                        "provider": "anthropic",
                        "model": "claude-sonnet-4-5",
                        "api_key": "sk-ant-9999",
                    }
                }
            }
        )
        # Guardar sin api_key conserva la clave
        providers.save_config(
            {"profiles": {"reasoning": {"temperature": 0.4}}}
        )
        assert providers.get_profile("reasoning")["api_key"] == "sk-ant-9999"

        providers.save_config(
            {"profiles": {"reasoning": {"clear_key": True}}}
        )
        assert providers.get_profile("reasoning")["api_key"] == ""
        assert providers.get_public_config()["profiles"]["reasoning"]["api_key_set"] is False

    def test_effective_model_by_provider(self):
        assert providers.effective_model("ollama", "llama3.2:3b") == "ollama/llama3.2:3b"
        assert (
            providers.effective_model("anthropic", "claude-sonnet-4-5")
            == "anthropic/claude-sonnet-4-5"
        )
        assert (
            providers.effective_model("nvidia", "meta/llama-3.1-70b-instruct")
            == "openai/meta/llama-3.1-70b-instruct"
        )
        assert providers.effective_model("openai", "gpt-4o-mini") == "openai/gpt-4o-mini"

    def test_provider_change_clears_previous_key(self, llm_env):
        providers.save_config(
            {
                "profiles": {
                    "fast": {
                        "provider": "openai",
                        "model": "gpt-4o-mini",
                        "api_key": "sk-openai-secret",
                    }
                }
            }
        )
        providers.save_config(
            {
                "profiles": {
                    "fast": {
                        "provider": "anthropic",
                        "model": "claude-haiku-4-5",
                    }
                }
            }
        )
        assert providers.get_profile("fast")["api_key"] == ""
        assert (
            providers.get_public_config()["profiles"]["fast"]["api_key_set"] is False
        )

    def test_opencode_adds_session_header(self, llm_env):
        providers.save_config(
            {
                "profiles": {
                    "fast": {
                        "provider": "opencode",
                        "model": "kimi-k3",
                        "base_url": "https://opencode.ai/inference/go/openai/v1",
                        "api_key": "oc_sk_test",
                    }
                }
            }
        )
        LLMConfig.clear_cache()
        params = LLMConfig.get_litellm_params("fast")
        assert params["model"] == "openai/kimi-k3"
        assert params["api_base"] == "https://opencode.ai/inference/go/openai/v1"
        assert params["extra_headers"]["x-opencode-session"].startswith("ses_")

        llm = LLMConfig.get_llm("fast")
        assert llm.model == "openai/kimi-k3"
        assert llm.kwargs["extra_headers"]["x-opencode-session"].startswith("ses_")

    def test_connection_key_applies_to_profile(self, llm_env):
        providers.save_connections(
            {
                "opencode": {
                    "base_url": "https://opencode.ai/inference/go/openai/v1",
                    "api_key": "oc_sk_connection_1234",
                }
            }
        )
        providers.save_config(
            {
                "profiles": {
                    "reasoning": {
                        "provider": "opencode",
                        "model": "deepseek-v4.1-flash",
                    }
                }
            }
        )
        LLMConfig.clear_cache()
        llm = LLMConfig.get_llm("reasoning")
        assert llm.api_key == "oc_sk_connection_1234"
        assert llm.model == "openai/deepseek-v4.1-flash"

        public = providers.get_public_config()
        assert public["connections"]["opencode"]["api_key_set"] is True
        assert "oc_sk_connection_1234" not in json.dumps(public)

    def test_resolve_arbitrary_model_selection(self, llm_env):
        providers.save_connections(
            {
                "opencode": {
                    "base_url": "https://opencode.ai/inference/go/openai/v1",
                    "api_key": "oc_sk_test_1234",
                }
            }
        )
        resolved = LLMConfig.resolve_model("opencode:kimi-k3")
        params = resolved["params"]
        assert resolved["selection"] == "opencode:kimi-k3"
        assert params["model"] == "openai/kimi-k3"
        assert params["api_base"] == "https://opencode.ai/inference/go/openai/v1"
        assert params["api_key"] == "oc_sk_test_1234"
        assert params["extra_headers"]["x-opencode-session"].startswith("ses_")

        local = LLMConfig.resolve_model("ollama:llama3.2:3b")
        assert local["params"]["model"] == "ollama/llama3.2:3b"
        assert "api_key" not in local["params"]


class TestProviderAPI:
    def test_get_config_and_providers(self, client):
        r = client.get("/llm/config")
        assert r.status_code == 200
        data = r.json()
        assert data["profiles"]["fast"]["provider"] == "ollama"
        assert data["config_path"].endswith("llm_config.json")

        r = client.get("/llm/providers")
        assert r.status_code == 200
        assert any(p["id"] == "openai" for p in r.json())

    def test_update_and_reset_config(self, client):
        r = client.put(
            "/llm/config",
            json={
                "profiles": {
                    "fast": {
                        "provider": "openai",
                        "model": "gpt-4o-mini",
                        "api_key": "sk-test-1234",
                    }
                }
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["profiles"]["fast"]["effective_model"] == "openai/gpt-4o-mini"
        assert r.json()["profiles"]["fast"]["api_key_set"] is True

        r = client.post("/llm/reset")
        assert r.status_code == 200
        assert r.json()["profiles"]["fast"]["provider"] == "ollama"
        assert r.json()["profiles"]["fast"]["api_key_set"] is False

    def test_update_connection_key(self, client):
        r = client.put(
            "/llm/config",
            json={
                "connections": {
                    "nvidia": {
                        "base_url": "https://integrate.api.nvidia.com/v1",
                        "api_key": "nvapi-test-1234",
                    }
                }
            },
        )
        assert r.status_code == 200, r.text
        data = r.json()
        connection = data["connections"]["nvidia"]
        assert connection["api_key_set"] is True
        assert connection["api_key_hint"].endswith("1234")
        assert "nvapi-test-1234" not in r.text

        r = client.post("/llm/reset")
        assert r.status_code == 200
        assert r.json()["connections"]["nvidia"]["api_key_set"] is False

    def test_test_endpoint_uses_openai_compatible_params(self, client, monkeypatch):
        import litellm

        captured = {}

        def fake_completion(**kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="OK"))]
            )

        monkeypatch.setattr(litellm, "completion", fake_completion)

        r = client.post(
            "/llm/test",
            json={
                "slot": "fast",
                "provider": "openai",
                "model": "gpt-4o-mini",
                "api_key": "sk-test",
            },
        )
        assert r.status_code == 200, r.text
        assert r.json()["ok"] is True
        assert captured["model"] == "openai/gpt-4o-mini"
        assert captured["api_key"] == "sk-test"
        assert captured["api_base"] == "https://api.openai.com/v1"

    def test_test_endpoint_requires_key(self, client, monkeypatch):
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        r = client.post(
            "/llm/test",
            json={
                "slot": "fast",
                "provider": "anthropic",
                "model": "claude-sonnet-4-5",
            },
        )
        assert r.status_code == 400
        assert "API key" in r.json()["detail"]
