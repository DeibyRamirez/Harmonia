"""Tests de MCP: persistencia, enmascarado y transportes stdio/HTTP."""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Queue

import pytest

from src.tools import mcp_store
from src.tools.mcp_client import (
    MASK,
    MCPServerConfig,
    mcp_client,
    mask_mapping,
    merge_masked_mapping,
)


class TestStoreAndMasking:
    def test_save_load_upsert_delete(self, tmp_path, monkeypatch):
        target = tmp_path / "mcp_servers.json"
        monkeypatch.setenv("MCP_SERVERS_PATH", str(target))

        mcp_store.save_servers(
            [
                {"name": "uno", "transport": "stdio", "command": "python"},
                {"name": "dos", "transport": "http", "url": "https://example.com/mcp"},
            ]
        )
        loaded = mcp_store.load_servers()
        assert [item["name"] for item in loaded] == ["uno", "dos"]

        mcp_store.upsert_server(
            {"name": "uno", "transport": "http", "url": "https://example.com/mcp"}
        )
        loaded = mcp_store.load_servers()
        assert len(loaded) == 2
        assert loaded[0]["name"] == "dos" or loaded[1]["name"] == "dos"
        assert next(item for item in loaded if item["name"] == "uno")["url"] == (
            "https://example.com/mcp"
        )

        mcp_store.delete_server("dos")
        assert [item["name"] for item in mcp_store.load_servers()] == ["uno"]

    def test_mask_and_merge_secrets(self):
        values = {"GITHUB_TOKEN": "ghp_secret", "PATH": "/bin"}
        masked = mask_mapping(values)
        assert masked["GITHUB_TOKEN"] == MASK
        assert masked["PATH"] == "/bin"

        merged = merge_masked_mapping(
            {"GITHUB_TOKEN": MASK, "PATH": "/otro"}, values
        )
        assert merged["GITHUB_TOKEN"] == "ghp_secret"
        assert merged["PATH"] == "/otro"

    def test_config_roundtrip(self):
        config = MCPServerConfig.from_dict(
            {
                "name": "remoto",
                "transport": "streamable-http",
                "url": "https://example.com/mcp",
                "headers": {"Authorization": "Bearer x"},
                "timeout": 45,
            }
        )
        assert config.normalized_transport() == "http"
        data = config.to_dict()
        assert data["transport"] == "http"
        assert data["headers"]["Authorization"] == "Bearer x"


class TestHTTPTransport:
    def test_http_roundtrip_and_session_header(self):
        class Handler(BaseHTTPRequestHandler):
            requests = []

            def log_message(self, *args):  # noqa: N802
                pass

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
                Handler.requests.append((body, dict(self.headers)))
                method = body.get("method")
                if method == "initialize":
                    payload = {
                        "jsonrpc": "2.0",
                        "id": body.get("id"),
                        "result": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "fake", "version": "1.0"},
                        },
                    }
                    raw = json.dumps(payload).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Mcp-Session-Id", "session-abc")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                    return
                if method == "notifications/initialized":
                    self.send_response(202)
                    self.end_headers()
                    return
                if method == "tools/list":
                    payload = {
                        "jsonrpc": "2.0",
                        "id": body.get("id"),
                        "result": {
                            "tools": [
                                {
                                    "name": "echo",
                                    "description": "Echo",
                                    "inputSchema": {"type": "object"},
                                }
                            ]
                        },
                    }
                elif method == "tools/call":
                    payload = {
                        "jsonrpc": "2.0",
                        "id": body.get("id"),
                        "result": {
                            "content": [
                                {
                                    "type": "text",
                                    "text": body.get("params", {})
                                    .get("arguments", {})
                                    .get("text", ""),
                                }
                            ]
                        },
                    }
                else:
                    payload = {
                        "jsonrpc": "2.0",
                        "id": body.get("id"),
                        "error": {"code": -32601, "message": "not found"},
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
        url = f"http://127.0.0.1:{server.server_port}/mcp"

        config = MCPServerConfig(
            name="test-http",
            transport="http",
            url=url,
            timeout=10,
        )
        mcp_client.register_server(config)
        try:
            assert mcp_client.start_server("test-http") is True
            tools = mcp_client.discover_tools("test-http")
            assert [tool.name for tool in tools] == ["echo"]
            result = mcp_client.call_tool("test-http", "echo", {"text": "hola"})
            assert result["content"][0]["text"] == "hola"

            session_headers = [
                headers.get("Mcp-Session-Id")
                for _, headers in Handler.requests
                if headers.get("Mcp-Session-Id")
            ]
            assert "session-abc" in session_headers
        finally:
            mcp_client.unregister_server("test-http")
            server.shutdown()
            server.server_close()


class TestSSETransport:
    def test_sse_roundtrip(self):
        queues = {}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # noqa: N802
                pass

            def do_GET(self):  # noqa: N802
                client = str(time.time_ns())
                messages = Queue()
                queues[client] = messages
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(
                    f"event: endpoint\ndata: /messages?client={client}\n\n".encode()
                )
                self.wfile.flush()
                try:
                    while True:
                        item = messages.get(timeout=5)
                        if item is None:
                            break
                        self.wfile.write(
                            f"event: message\ndata: {json.dumps(item)}\n\n".encode()
                        )
                        self.wfile.flush()
                except Exception:
                    pass
                finally:
                    queues.pop(client, None)

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
                client = self.path.split("client=", 1)[-1]
                messages = queues.get(client)
                method = body.get("method")
                result = None
                if method == "initialize":
                    result = {
                        "jsonrpc": "2.0",
                        "id": body.get("id"),
                        "result": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {},
                            "serverInfo": {"name": "sse", "version": "1"},
                        },
                    }
                elif method == "tools/list":
                    result = {
                        "jsonrpc": "2.0",
                        "id": body.get("id"),
                        "result": {
                            "tools": [
                                {
                                    "name": "hello",
                                    "description": "Hello",
                                    "inputSchema": {"type": "object"},
                                }
                            ]
                        },
                    }
                elif method == "tools/call":
                    result = {
                        "jsonrpc": "2.0",
                        "id": body.get("id"),
                        "result": {"content": [{"type": "text", "text": "sse-ok"}]},
                    }
                if result is not None and messages is not None:
                    messages.put(result)
                self.send_response(202)
                self.end_headers()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        config = MCPServerConfig(
            name="test-sse",
            transport="sse",
            url=f"http://127.0.0.1:{server.server_port}/sse",
            timeout=10,
        )
        mcp_client.register_server(config)
        try:
            assert mcp_client.start_server("test-sse") is True
            assert [tool.name for tool in mcp_client.discover_tools("test-sse")] == [
                "hello"
            ]
            result = mcp_client.call_tool("test-sse", "hello", {})
            assert result["content"][0]["text"] == "sse-ok"
        finally:
            mcp_client.unregister_server("test-sse")
            server.shutdown()
            server.server_close()


class TestStdioTransport:
    def test_stdio_roundtrip(self, tmp_path):
        script = tmp_path / "fake_mcp.py"
        script.write_text(
            """
import json
import sys

for line in sys.stdin:
    try:
        msg = json.loads(line)
    except Exception:
        continue
    method = msg.get("method")
    if method == "initialize":
        out = {"jsonrpc": "2.0", "id": msg["id"], "result": {"protocolVersion": "2024-11-05", "capabilities": {}, "serverInfo": {"name": "fake", "version": "1"}}}
    elif method == "notifications/initialized":
        continue
    elif method == "tools/list":
        out = {"jsonrpc": "2.0", "id": msg["id"], "result": {"tools": [{"name": "ping", "description": "Ping", "inputSchema": {"type": "object"}}]}}
    elif method == "tools/call":
        out = {"jsonrpc": "2.0", "id": msg["id"], "result": {"content": [{"type": "text", "text": "pong"}]}}
    else:
        out = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": "not found"}}
    print(json.dumps(out), flush=True)
""",
            encoding="utf-8",
        )
        config = MCPServerConfig(
            name="test-stdio",
            command=sys.executable,
            args=[str(script)],
            transport="stdio",
            timeout=10,
        )
        mcp_client.register_server(config)
        try:
            assert mcp_client.start_server("test-stdio") is True
            assert [tool.name for tool in mcp_client.discover_tools("test-stdio")] == [
                "ping"
            ]
            result = mcp_client.call_tool("test-stdio", "ping", {})
            assert result["content"][0]["text"] == "pong"
        finally:
            mcp_client.unregister_server("test-stdio")
