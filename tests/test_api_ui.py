"""Tests de la UI web (React build) y catálogo de tools."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app


DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app()) as c:
        yield c


class TestToolsEndpoint:
    def test_tools_catalog(self, client):
        r = client.get("/tools")
        assert r.status_code == 200
        tools = r.json()
        assert len(tools) >= 17
        names = {t["name"] for t in tools}
        assert {"read_file", "write_file", "http_get", "sqlite_query", "git_status"} <= names

    def test_tools_filter_by_category(self, client):
        r = client.get("/tools?category=git")
        assert r.status_code == 200
        tools = r.json()
        assert tools
        assert all(t["category"] == "git" for t in tools)


class TestAgentsEndpoint:
    def test_agent_types_are_json_serializable(self, client):
        r = client.get("/agents/types")
        assert r.status_code == 200
        data = r.json()
        assert "investigador" in data
        tools = data["investigador"]["default_tools"]
        assert tools and all(isinstance(t, str) for t in tools)


class TestWebUI:
    def test_index_html_present(self):
        assert (DIST / "index.html").exists(), "Ejecuta `npm run build` en frontend/"

    @pytest.mark.skipif(not (DIST / "index.html").exists(), reason="UI no compilada")
    def test_ui_root_serves_spa(self, client):
        r = client.get("/ui/")
        assert r.status_code == 200
        assert "text/html" in r.headers["content-type"]
        assert '<div id="root">' in r.text
        assert "/ui/assets/" in r.text

    @pytest.mark.skipif(not (DIST / "index.html").exists(), reason="UI no compilada")
    def test_app_redirects_to_ui(self, client):
        r = client.get("/app", follow_redirects=False)
        assert r.status_code in (302, 307, 308)
        assert r.headers["location"] == "/ui/"

    @pytest.mark.skipif(not (DIST / "index.html").exists(), reason="UI no compilada")
    def test_ui_assets_served(self, client):
        # Extraer un asset del index y pedirlo
        import re

        html = client.get("/ui/").text
        assets = re.findall(r"/ui/assets/[^\"']+", html)
        assert assets, "index.html debe referenciar assets"
        r = client.get(assets[0])
        assert r.status_code == 200
        assert len(r.content) > 100
