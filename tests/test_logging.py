"""Tests para logging estructurado y correlation_id."""
import pytest

from src.core.logging import (
    correlation_scope,
    get_correlation_id,
    reset_correlation_id,
    set_correlation_id,
    setup_logging,
)


class TestCorrelationId:
    def test_default_is_none(self):
        assert get_correlation_id() is None

    def test_set_and_reset(self):
        token = set_correlation_id("crew-abc123")
        try:
            assert get_correlation_id() == "crew-abc123"
        finally:
            reset_correlation_id(token)
        assert get_correlation_id() is None

    def test_context_manager_restores(self):
        with correlation_scope("crew-xyz"):
            assert get_correlation_id() == "crew-xyz"
        assert get_correlation_id() is None

    def test_nested_scopes(self):
        with correlation_scope("outer"):
            with correlation_scope("inner"):
                assert get_correlation_id() == "inner"
            assert get_correlation_id() == "outer"


class TestSetupLogging:
    def test_setup_text_idempotent(self, monkeypatch):
        from src.config.settings import settings

        monkeypatch.setattr(settings, "log_format", "text")
        setup_logging(force=True)
        setup_logging()  # idempotente, no debe fallar

        from loguru import logger

        logger.info("test de logging text con correlation_id")

    def test_setup_json(self, monkeypatch):
        from src.config.settings import settings

        monkeypatch.setattr(settings, "log_format", "json")
        setup_logging(force=True)

        from loguru import logger

        with correlation_scope("log-json-test"):
            logger.info("test de logging json")

        # Restaurar formato texto para el resto de la suite
        monkeypatch.setattr(settings, "log_format", "text")
        setup_logging(force=True)
