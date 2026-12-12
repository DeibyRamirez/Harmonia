"""Tests de ejecución REAL de tools (no solo schemas).

Regresión BUG-022: FileSystemTool/ShellTool eran abstractas sin `_run`
-> read_file/list_files/write_file fallaban en runtime con
"Can't instantiate abstract class".
"""
import json
import os

import pytest

from src.tools.herramientas import (
    TOOL_FUNCTIONS,
    delete_file,
    list_files,
    read_file,
    run_command,
    sqlite_schema,
    write_file,
    get_available_tools,
)


class TestFilesystemToolsRuntime:
    def test_read_file_real(self):
        content = read_file.run(path="README.md")
        assert "Harmonia" in content
        assert "plataforma local-first" in content.lower()

    def test_list_files_real(self):
        result = list_files.run(path=".", pattern="*.md")
        parsed = json.loads(result)
        assert any(f["name"] == "README.md" for f in parsed)

    def test_write_read_delete_roundtrip(self):
        path = "outputs/_tool_runtime_test.txt"
        content = "hola tools runtime 123"

        msg = write_file.run(path=path, content=content)
        assert "escrito" in msg.lower()

        assert read_file.run(path=path) == content

        msg = delete_file.run(path=path)
        assert "eliminado" in msg.lower()
        assert not os.path.exists(path)

    def test_run_command_real(self):
        # `python --version` está en allowlist y es inocuo
        out = run_command.run(command="python --version")
        assert "Python" in out


class TestSQLiteToolsRuntime:
    def test_sqlite_schema_real(self):
        result = sqlite_schema.run()
        parsed = json.loads(result)
        assert "crewexecution" in parsed


class TestObservedTools:
    def test_get_available_tools_returns_observed(self):
        tools = get_available_tools(["read_file", "list_files"])
        names = [t.name for t in tools]
        assert names == ["read_file", "list_files"]
        # Son ejecutables (subclase con _run implementado)
        assert tools[0]._run is not None

    def test_observed_tool_publishes_event(self):
        """La tool instrumentada publica tool.completed (métricas)."""
        from src.core.message_bus import Topics, message_bus

        received = []

        def handler(event):
            received.append(event)

        message_bus.subscribe(Topics.TOOL_COMPLETED, handler)
        try:
            tools = get_available_tools(["read_file"])
            tools[0].run(path="README.md")
            assert any(
                e.payload.get("tool") == "read_file" for e in received
            )
        finally:
            message_bus.unsubscribe(Topics.TOOL_COMPLETED, handler)
