"""Pruebas del launcher de escritorio (sin abrir ventanas)."""
from __future__ import annotations

import os
import socket
from pathlib import Path

import desktop

ENV_KEYS = (
    "AGENTS_CUSTOM_DIR",
    "CHATS_DIR",
    "CHAT_DB_PATH",
    "MEDIA_DIR",
    "DATABASE_URL",
    "LLM_CONFIG_PATH",
    "LLM_CONNECTIONS_PATH",
    "MCP_SERVERS_PATH",
    "SERVICE_CONNECTIONS_PATH",
)


def test_window_size_fits_screen_bounds() -> None:
    width, height = desktop.window_size()
    assert 1000 <= width <= desktop.DEFAULT_WIDTH
    assert 640 <= height <= desktop.DEFAULT_HEIGHT


def test_free_port_is_bindable() -> None:
    port = desktop.free_port()
    assert 1024 <= port <= 65535
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", port))


def test_prepare_environment_creates_portable_layout(
    tmp_path: Path, monkeypatch
) -> None:
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    seed_dir = tmp_path / "seed"
    (seed_dir / "agents_custom_seed").mkdir(parents=True)
    (seed_dir / "agents_custom_seed" / "demo.md").write_text(
        "# Demo\n", encoding="utf-8"
    )

    monkeypatch.setattr(desktop, "bundle_directory", lambda: seed_dir)
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)

    previous_cwd = Path.cwd()
    try:
        desktop.prepare_environment(app_dir)

        assert Path.cwd() == app_dir
        for folder in ("data", "data/chats", "media", "logs", "outputs", "agents_custom"):
            assert (app_dir / folder).is_dir()
        assert (app_dir / "agents_custom" / "demo.md").is_file()
        assert os.environ["MEDIA_DIR"] == str(app_dir / "media")
        assert os.environ["CHAT_DB_PATH"] == str(app_dir / "data" / "chat_memory.db")
        assert os.environ["LLM_CONFIG_PATH"] == str(app_dir / "data" / "llm_config.json")
        assert os.environ["DATABASE_URL"].endswith("data/sistema_agentes.db")

        # Si ya hay agentes propios, no se vuelve a sembrar.
        (app_dir / "agents_custom" / "mio.md").write_text("# Mío\n", encoding="utf-8")
        desktop.prepare_environment(app_dir)
        names = sorted(p.name for p in (app_dir / "agents_custom").glob("*.md"))
        assert names == ["demo.md", "mio.md"]
    finally:
        os.chdir(previous_cwd)
