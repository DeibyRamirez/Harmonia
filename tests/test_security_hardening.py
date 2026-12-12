"""Pruebas de hardening: CORS, WebSocket Origin y allowlist de shell."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from src.api.websocket import is_allowed_origin, is_valid_client_id
from src.config.settings import Settings
from src.core.exceptions import ToolValidationError
from src.tools.herramientas import ShellTool


def test_default_api_host_is_localhost(monkeypatch) -> None:
    monkeypatch.delenv("API_HOST", raising=False)
    settings = Settings(_env_file=None)
    assert settings.api_host == "127.0.0.1"


@pytest.mark.parametrize(
    "origin, host, allowed",
    [
        (None, "127.0.0.1:8000", True),
        ("http://127.0.0.1:53409", "127.0.0.1:53409", True),
        ("http://localhost:5173", "127.0.0.1:8000", True),
        ("http://192.168.1.10:8000", "192.168.1.10:8000", True),
        ("https://evil.example", "127.0.0.1:8000", False),
        ("http://192.168.1.10:8000", "127.0.0.1:8000", False),
        ("null", "127.0.0.1:8000", False),
        ("file:///C:/tmp/page.html", "127.0.0.1:8000", False),
    ],
)
def test_websocket_origin_policy(origin, host, allowed) -> None:
    assert is_allowed_origin(origin, host) is allowed


def test_websocket_client_id_policy() -> None:
    assert is_valid_client_id("ui-abc123")
    assert is_valid_client_id("test_client")
    assert not is_valid_client_id("")
    assert not is_valid_client_id("bad id")
    assert not is_valid_client_id("x" * 65)


def test_websocket_endpoint_rejects_remote_origin() -> None:
    from src.api.main import create_app

    with TestClient(create_app()) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(
                "/ws/evil", headers={"origin": "https://evil.example"}
            ) as socket:
                socket.receive_json()


def test_cors_only_allows_dev_origins() -> None:
    from src.api.main import create_app

    client = TestClient(create_app())
    allowed = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    denied = client.options(
        "/health",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers


def test_shell_allowlist_rejects_arbitrary_absolute_paths() -> None:
    shell = ShellTool()
    assert shell._validate_command("ls -la")
    assert shell._validate_command("C:/Windows/System32/python.exe -V")
    with pytest.raises(ToolValidationError):
        shell._validate_command("/tmp/evil.sh")
    with pytest.raises(ToolValidationError):
        shell._validate_command("./evil")
