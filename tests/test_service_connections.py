"""Tests de conexiones externas (almacenamiento, enmascarado y HTTP)."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.config import service_connections
from src.tools.service_tools import SERVICE_TOOLS


class TestServiceStore:
    def test_save_and_mask(self, tmp_path, monkeypatch):
        monkeypatch.setenv(
            "SERVICE_CONNECTIONS_PATH", str(tmp_path / "connections.json")
        )
        public = service_connections.save_connection(
            "figma",
            {
                "base_url": "https://api.figma.com/v1",
                "api_key": "figd_secret_token",
                "enabled": True,
                "test_path": "/me",
            },
        )
        assert public["api_key_set"] is True
        assert "figd_secret_token" not in json.dumps(public)
        assert public["api_key_hint"].endswith("oken")

        stored = service_connections.get_connection("figma")
        assert stored["api_key"] == "figd_secret_token"

        public_again = service_connections.save_connection(
            "figma",
            {"api_key": "••••••••", "enabled": True},
        )
        assert public_again["api_key_set"] is True
        assert service_connections.get_connection("figma")["api_key"] == (
            "figd_secret_token"
        )

    def test_requires_token_before_enable(self, tmp_path, monkeypatch):
        monkeypatch.setenv(
            "SERVICE_CONNECTIONS_PATH", str(tmp_path / "connections.json")
        )
        service_connections.reset_connection("figma")
        try:
            service_connections.save_connection(
                "figma",
                {"enabled": True},
            )
        except service_connections.ServiceConnectionError as exc:
            assert "token" in str(exc).lower()
        else:
            raise AssertionError("Debería exigir token")


class TestServiceHTTP:
    def test_figma_header_and_request(self, tmp_path, monkeypatch):
        monkeypatch.setenv(
            "SERVICE_CONNECTIONS_PATH", str(tmp_path / "connections.json")
        )

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # noqa: N802
                pass

            def do_GET(self):  # noqa: N802
                auth = self.headers.get("X-Figma-Token")
                payload = {
                    "ok": True,
                    "path": self.path,
                    "auth": auth,
                }
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            service_connections.save_connection(
                "figma",
                {
                    "base_url": f"http://127.0.0.1:{server.server_port}",
                    "api_key": "figd_test",
                    "enabled": True,
                    "test_path": "/me",
                },
            )
            result = service_connections.test_connection("figma")
            assert result["ok"] is True
            data = service_connections.request("figma", "GET", "/me")
            assert data["auth"] == "figd_test"
            assert data["path"] == "/me"

            tool = SERVICE_TOOLS["service_request"]
            output = tool.func(
                connection="figma", method="GET", path="/me", query=None, body=None
            )
            parsed = json.loads(output)
            assert parsed["ok"] is True
            assert parsed["data"]["auth"] == "figd_test"
        finally:
            server.shutdown()
            server.server_close()


class TestConnectionsAPI:
    def test_api_masks_and_tests(self, tmp_path, monkeypatch):
        monkeypatch.setenv(
            "SERVICE_CONNECTIONS_PATH", str(tmp_path / "connections.json")
        )
        with TestClient(create_app()) as client:
            response = client.get("/connections")
            assert response.status_code == 200
            body = response.json()
            assert "google_drive" in body["connections"]
            assert body["connections"]["figma"]["api_key_set"] is False

            response = client.put(
                "/connections/figma",
                json={
                    "base_url": "https://api.figma.com/v1",
                    "api_key": "figd_api_token",
                    "enabled": False,
                    "test_path": "/me",
                },
            )
            assert response.status_code == 200
            assert "figd_api_token" not in response.text
            assert response.json()["connections"]["figma"]["api_key_set"] is True

            response = client.delete("/connections/figma")
            assert response.status_code == 200
            assert response.json()["connections"]["figma"]["api_key_set"] is False
