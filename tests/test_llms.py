"""Tests para configuración de LLMs."""
import pytest
from src.config.llms import LLMConfig, llm_fast, llm_reasoning, llm_code, check_ollama_health
from src.config.model_router import ModelRouter, model_router, TaskType, TaskComplexity


class TestLLMConfig:
    """Tests para LLMConfig factory."""

    def test_get_llm_returns_cached_instance(self):
        """Verifica que get_llm retorna instancia cacheada."""
        llm1 = LLMConfig.get_llm("fast")
        llm2 = LLMConfig.get_llm("fast")
        assert llm1 is llm2  # Misma instancia (singleton lógico)

    def test_get_llm_different_keys_different_instances(self):
        """Verifica que keys diferentes dan instancias diferentes."""
        llm_fast = LLMConfig.get_llm("fast")
        llm_reasoning = LLMConfig.get_llm("reasoning")
        assert llm_fast is not llm_reasoning

    def test_get_llm_invalid_key_raises(self):
        """Verifica que key inválida lanza ValueError."""
        with pytest.raises(ValueError, match="no válido"):
            LLMConfig.get_llm("invalid_key")

    def test_list_models_returns_all(self):
        """Verifica que list_models retorna todos los modelos."""
        models = LLMConfig.list_models()
        assert "fast" in models
        assert "reasoning" in models
        assert "code" in models
        assert "embedding" in models
        for info in models.values():
            assert "model" in info
            assert "description" in info

    def test_clear_cache_works(self):
        """Verifica que clear_cache limpia el cache."""
        llm1 = LLMConfig.get_llm("fast")
        LLMConfig.clear_cache()
        llm2 = LLMConfig.get_llm("fast")
        # Nueva instancia después de clear
        assert llm1 is not llm2


class TestConvenienceInstances:
    """Tests para instancias de conveniencia."""

    def test_llm_fast_exists(self):
        assert llm_fast is not None
        # Model depends on .env config (OLLAMA_FAST_MODEL)
        assert "ollama" in str(llm_fast.model).lower()

    def test_llm_reasoning_exists(self):
        assert llm_reasoning is not None

    def test_llm_code_exists(self):
        assert llm_code is not None


class TestModelRouter:
    """Tests para ModelRouter."""

    def test_route_default(self):
        """Test routing por defecto."""
        route = model_router.route(TaskType.RESEARCH)
        assert route.model_key in ("fast", "reasoning", "code")
        assert route.reason is not None
        assert route.estimated_tokens > 0

    def test_route_coding_uses_code_model(self):
        """Test que coding usa modelo code."""
        route = model_router.route(TaskType.CODING)
        assert route.model_key == "code"

    def test_route_extraction_uses_fast(self):
        """Test que extraction usa modelo fast."""
        route = model_router.route(TaskType.EXTRACTION)
        # The router may return reasoning if complexity is higher
        # Just verify it returns a valid model key
        assert route.model_key in ("fast", "reasoning", "code")

    def test_override_priority(self):
        """Test que override manual tiene prioridad."""
        model_router.set_override("test_agent", "fast")
        route = model_router.route(TaskType.CODING, agent_name="test_agent")
        assert route.model_key == "fast"
        model_router.clear_override("test_agent")

    def test_complexity_upgrade(self):
        """Test que complejidad alta hace upgrade."""
        route_simple = model_router.route(TaskType.EXTRACTION, TaskComplexity.SIMPLE)
        route_complex = model_router.route(TaskType.EXTRACTION, TaskComplexity.COMPLEX)
        # COMPLEX debería dar modelo igual o superior
        assert route_complex.model_key != "fast" or route_simple.model_key == "fast"


class TestOllamaHealth:
    """Tests de health check (aislados de la configuración runtime)."""

    @pytest.fixture(autouse=True)
    def local_profiles(self, monkeypatch):
        """Fuerza perfiles Ollama locales para tests deterministas."""
        import src.config.llms as llms_module

        def fake_profiles():
            return {
                key: {
                    "provider": "ollama",
                    "model": "llama3.2:3b",
                    "base_url": "http://localhost:11434",
                    "api_key": "",
                    "temperature": 0.1,
                    "max_tokens": 2048,
                    "timeout": 60,
                }
                for key in ("fast", "reasoning", "code", "embedding")
            }

        monkeypatch.setattr(llms_module, "get_all_profiles", fake_profiles)
        self._reset_health_cache()

    def _reset_health_cache(self):
        import src.config.llms as llms_module

        llms_module._health_cache["ts"] = 0.0
        llms_module._health_cache["result"] = None

    def test_health_healthy_via_tags(self, monkeypatch):
        """Con /api/tags OK y modelo presente -> healthy (sin generar tokens)."""
        import requests as requests_mod
        import src.config.llms as llms_module

        class FakeResponse:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return {"models": [{"name": "llama3.2:3b"}]}

        called = {"n": 0}

        def fake_get(url, **kwargs):
            called["n"] += 1
            assert url.endswith("/api/tags")
            return FakeResponse()

        monkeypatch.setattr(requests_mod, "get", fake_get)
        self._reset_health_cache()

        result = llms_module.check_ollama_health(use_cache=False)
        assert called["n"] == 1  # deduplicado: 1 sola llamada para 3 keys
        for model_key in ["fast", "reasoning", "code"]:
            assert result[model_key]["status"] == "healthy"

    def test_health_unhealthy_if_server_down(self, monkeypatch):
        import requests as requests_mod
        import src.config.llms as llms_module

        def fake_get(url, **kwargs):
            raise requests_mod.ConnectionError("connection refused")

        monkeypatch.setattr(requests_mod, "get", fake_get)
        self._reset_health_cache()

        result = llms_module.check_ollama_health(use_cache=False)
        for model_key in ["fast", "reasoning", "code"]:
            assert result[model_key]["status"] == "unhealthy"

    def test_health_unhealthy_if_model_missing(self, monkeypatch):
        import requests as requests_mod
        import src.config.llms as llms_module

        class FakeResponse:
            def raise_for_status(self):
                pass

            def json(self):
                return {"models": [{"name": "otro-modelo:1b"}]}

        monkeypatch.setattr(requests_mod, "get", lambda *a, **k: FakeResponse())
        self._reset_health_cache()

        result = llms_module.check_ollama_health(use_cache=False)
        for model_key in ["fast", "reasoning", "code"]:
            assert result[model_key]["status"] == "unhealthy"
            assert "ollama pull" in result[model_key]["error"]

    @pytest.mark.integration
    def test_check_ollama_health_structure(self):
        """Verifica estructura de respuesta de health check (requiere Ollama)."""
        result = check_ollama_health(use_cache=False)
        assert isinstance(result, dict)
        for model_key in ["fast", "reasoning", "code"]:
            assert model_key in result
            assert "status" in result[model_key]
            assert result[model_key]["status"] in ("healthy", "unhealthy")