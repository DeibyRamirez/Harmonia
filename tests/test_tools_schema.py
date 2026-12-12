"""Tests de schemas de tools: defaults preservados (fix CrewAI 0.80)."""
import pytest

from src.tools.herramientas import (
    http_get,
    http_post,
    list_files,
    read_file,
    run_command,
    sqlite_query,
    sqlite_schema,
    write_file,
)


class TestToolSchemas:
    """El decorador @tool de CrewAI 0.80 pierde defaults; verificamos el fix."""

    def test_http_get_only_url_required(self):
        schema = http_get.args_schema.model_json_schema()
        assert schema.get("required") == ["url"]
        # headers y timeout existen pero con default
        assert "headers" in schema["properties"]
        assert "timeout" in schema["properties"]

    def test_sqlite_query_only_query_required(self):
        schema = sqlite_query.args_schema.model_json_schema()
        assert schema.get("required") == ["query"]

    def test_sqlite_schema_no_required_params(self):
        schema = sqlite_schema.args_schema.model_json_schema()
        assert schema.get("required", []) == []

    def test_read_file_only_path_required(self):
        schema = read_file.args_schema.model_json_schema()
        assert schema.get("required") == ["path"]

    def test_write_file_content_required(self):
        schema = write_file.args_schema.model_json_schema()
        assert set(schema.get("required", [])) == {"path", "content"}

    def test_list_files_no_required_params(self):
        schema = list_files.args_schema.model_json_schema()
        assert schema.get("required", []) == []

    def test_run_command_only_command_required(self):
        schema = run_command.args_schema.model_json_schema()
        assert schema.get("required") == ["command"]

    def test_http_post_only_url_required(self):
        schema = http_post.args_schema.model_json_schema()
        assert schema.get("required") == ["url"]

    def test_defaults_present_in_schema(self):
        schema = http_get.args_schema.model_json_schema()
        assert schema["properties"]["timeout"].get("default") == 30
        assert schema["properties"]["headers"].get("default") is None
