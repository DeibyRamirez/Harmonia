"""Tests de modalidades, extracción multimodal y generación de media."""
from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.agents.custom_agents import _extract_content_blocks
from src.config.llms import LLMConfig
from src.config.model_kinds import detect_model_kind
from src.generation import media
from src.generation.media_store import media_root

PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "YAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


def test_model_kind_detection():
    assert detect_model_kind("gpt-4o") == "chat"
    assert detect_model_kind("dall-e-3") == "image"
    assert detect_model_kind("gpt-image-1") == "image"
    assert detect_model_kind("sora") == "video"
    assert detect_model_kind("runway-gen3") == "video"
    assert detect_model_kind("nomic-embed-text") == "embedding"


def test_extract_multimodal_blocks():
    message = SimpleNamespace(
        content=[
            {"type": "text", "text": "Mira esto:"},
            {"type": "image_url", "image_url": {"url": "https://example.com/a.png"}},
            {"type": "video_url", "video_url": {"url": "https://example.com/a.mp4"}},
        ]
    )
    blocks = _extract_content_blocks(message)
    assert blocks[0] == {"type": "text", "text": "Mira esto:"}
    assert blocks[1]["type"] == "image"
    assert blocks[1]["url"] == "https://example.com/a.png"
    assert blocks[2]["type"] == "video"


class _MediaHandler(BaseHTTPRequestHandler):
    requests = []

    def log_message(self, *args):  # noqa: N802
        pass

    def _json(self, payload):
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/video.mp4"):
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", "8")
            self.end_headers()
            self.wfile.write(b"fake-mp4")
            return
        if self.path.startswith("/videos/v1"):
            self._json({"status": "completed", "url": f"http://127.0.0.1:{self.server.server_port}/video.mp4"})
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        _MediaHandler.requests.append((self.path, body))
        if self.path.startswith("/images/generations"):
            self._json({"data": [{"b64_json": base64.b64encode(PNG_BYTES).decode()}]})
        elif self.path.startswith("/videos"):
            self._json({"id": "v1", "status": "queued"})
        else:
            self.send_response(404)
            self.end_headers()


@pytest.fixture()
def fake_media_server(monkeypatch, tmp_path):
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), _MediaHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def _patch_selection(monkeypatch, base_url):
    monkeypatch.setattr(
        LLMConfig,
        "resolve_model",
        classmethod(
            lambda cls, selection: {
                "selection": selection,
                "provider": "custom",
                "model": selection.split(":", 1)[-1],
                "effective_model": "openai/" + selection.split(":", 1)[-1],
                "params": {
                    "api_base": base_url,
                    "api_key": "test-key",
                    "model": "openai/" + selection.split(":", 1)[-1],
                },
            }
        ),
    )
    monkeypatch.setattr(
        media,
        "get_connection",
        lambda provider: {
            "provider": "custom",
            "base_url": base_url,
            "api_key": "test-key",
            "image_endpoint": "/images/generations",
            "video_endpoint": "/videos",
        },
    )


class TestGenerateMedia:
    def test_image_b64_saved_locally(self, fake_media_server, monkeypatch):
        base = f"http://127.0.0.1:{fake_media_server.server_port}"
        _patch_selection(monkeypatch, base)
        result = media.generate_media("custom:dall-e-3", "un gato", size="512x512")
        assert result["modality"] == "image"
        assert result["content_blocks"][0]["type"] == "text"
        image = result["content_blocks"][1]
        assert image["type"] == "image"
        assert image["url"].startswith("/media/")
        assert image["size_bytes"] == len(PNG_BYTES)
        assert any(
            path == "/images/generations" for path, _ in _MediaHandler.requests
        )

    def test_video_job_polling(self, fake_media_server, monkeypatch):
        base = f"http://127.0.0.1:{fake_media_server.server_port}"
        _patch_selection(monkeypatch, base)
        monkeypatch.setattr(media.time, "sleep", lambda _: None)
        result = media.generate_media(
            "custom:sora", "un coche", size="1280x720", duration=5
        )
        assert result["modality"] == "video"
        video = result["content_blocks"][1]
        assert video["type"] == "video"
        assert video["url"].startswith("/media/")
        assert video["size_bytes"] == 8


class TestMediaChatAPI:
    def test_chat_returns_media_blocks(self, monkeypatch, tmp_path):
        monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
        from fastapi.testclient import TestClient
        from src.api.main import create_app

        monkeypatch.setattr(
            "src.api.routes.chat.generate_media",
            lambda *args, **kwargs: {
                "reply": "Imagen generada",
                "content_blocks": [
                    {"type": "text", "text": "Imagen generada"},
                    {"type": "image", "url": "/media/test.png", "mime": "image/png"},
                ],
                "modality": "image",
                "model": "openai/dall-e-3",
                "provider": "custom",
                "duration_seconds": 1.0,
            },
        )
        monkeypatch.setattr(
            "src.api.routes.chat.LLMConfig.resolve_model",
            classmethod(
                lambda cls, selection: {
                    "provider": "custom",
                    "model": "dall-e-3",
                    "effective_model": "openai/dall-e-3",
                    "selection": "custom:dall-e-3",
                    "params": {},
                }
            ),
        )
        with patch("src.api.routes.chat.append_message"), patch(
            "src.api.routes.chat.get_messages", return_value=[]
        ), patch(
            "src.api.routes.chat.record_activity",
            return_value={"updated": True, "due_for_learning": False},
        ):
            with TestClient(create_app()) as client:
                response = client.post(
                    "/agents/chat",
                    json={
                        "agent_id": "builtin:arquitecto",
                        "message": "dibuja un gato",
                        "model": "custom:dall-e-3",
                    },
                )
                assert response.status_code == 200
                body = response.json()
                assert body["modality"] == "image"
                assert body["content_blocks"][1]["type"] == "image"
                assert body["reply"] == "Imagen generada"
