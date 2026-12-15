"""Tests for MCP config loading and the read-only stdio client."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from jarvis_core.mcp_client import (
    McpCallError,
    McpServerConfig,
    call_read_only,
    load_mcp_servers,
)

pytest.importorskip("mcp", reason="needs the mcp extra")

FAKE_SERVER = Path(__file__).with_name("fake_server.py")


def _server(
    *,
    name: str = "fake",
    command: tuple[str, ...] | None = None,
    timeout_seconds: float = 10.0,
) -> McpServerConfig:
    return McpServerConfig(
        name=name,
        command=command or (sys.executable, str(FAKE_SERVER)),
        timeout_seconds=timeout_seconds,
    )


# ── config.py ───────────────────────────────────────────────────────────


def test_load_missing_file_returns_empty(tmp_path: Path) -> None:
    assert load_mcp_servers(tmp_path / "missing.json") == {}


def test_load_valid_config_expands_home_and_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    config_path = tmp_path / "mcp.json"
    config_path.write_text(
        json.dumps(
            {
                "servers": {
                    "canvas": {
                        "command": ["~/bin/canvas-server", "--stdio"],
                        "cwd": "~/work",
                        "timeout_seconds": 12,
                    },
                    "defaults": {"command": ["/abs/server"]},
                }
            }
        ),
        encoding="utf-8",
    )

    servers = load_mcp_servers(config_path)

    assert set(servers) == {"canvas", "defaults"}
    canvas = servers["canvas"]
    assert canvas.name == "canvas"
    assert canvas.command == (str(home / "bin" / "canvas-server"), "--stdio")
    assert canvas.cwd == home / "work"
    assert canvas.timeout_seconds == 12.0
    defaults = servers["defaults"]
    assert defaults.command == ("/abs/server",)
    assert defaults.cwd is None
    assert defaults.timeout_seconds == 30.0


def test_load_invalid_json_returns_empty_without_logging_content(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "SECRET_FILE_CONTENT"
    config_path = tmp_path / "mcp.json"
    config_path.write_text("not json " + secret, encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        assert load_mcp_servers(config_path) == {}

    assert secret not in caplog.text
    assert caplog.records


def test_load_skips_invalid_entries_and_logs_names_only(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    config_path = tmp_path / "mcp.json"
    config_path.write_text(
        json.dumps(
            {
                "servers": {
                    "good": {"command": ["/bin/true"]},
                    "empty": {"command": []},
                    "not_list": {"command": "/bin/true"},
                    "bad_element": {"command": ["/bin/true", 3]},
                    "empty_element": {"command": ["/bin/true", ""]},
                    "zero_timeout": {"command": ["/bin/true"], "timeout_seconds": 0},
                    "negative_timeout": {"command": ["/bin/true"], "timeout_seconds": -1},
                    "bool_timeout": {"command": ["/bin/true"], "timeout_seconds": True},
                    "string_timeout": {"command": ["/bin/true"], "timeout_seconds": "30"},
                    "bad_cwd": {"command": ["/bin/true"], "cwd": 5},
                    "with_env": {
                        "command": ["/bin/true"],
                        "env": {"SECRET_TOKEN": "leak-me"},
                    },
                    "not_object": ["/bin/true"],
                }
            }
        ),
        encoding="utf-8",
    )

    with caplog.at_level(logging.WARNING):
        servers = load_mcp_servers(config_path)

    assert set(servers) == {"good"}
    for name in (
        "empty",
        "not_list",
        "bad_element",
        "empty_element",
        "zero_timeout",
        "negative_timeout",
        "bool_timeout",
        "string_timeout",
        "bad_cwd",
        "with_env",
        "not_object",
    ):
        assert name in caplog.text
    assert "leak-me" not in caplog.text
    assert "SECRET_TOKEN" not in caplog.text
    assert "/bin/true" not in caplog.text


def test_load_invalid_top_level_returns_empty(tmp_path: Path) -> None:
    config_path = tmp_path / "mcp.json"
    config_path.write_text(json.dumps({"servers": []}), encoding="utf-8")
    assert load_mcp_servers(config_path) == {}
    config_path.write_text(json.dumps([]), encoding="utf-8")
    assert load_mcp_servers(config_path) == {}


# ── client.py (real stdio calls) ────────────────────────────────────────


async def test_read_only_call_returns_text() -> None:
    text = await call_read_only(
        _server(),
        "read_only",
        {"value": "hola mundo"},
        allowed=frozenset({"read_only"}),
    )
    assert text == "hola mundo"


async def test_multiple_text_blocks_joined_and_other_blocks_ignored() -> None:
    text = await call_read_only(
        _server(),
        "multi_blocks",
        {},
        allowed=frozenset({"multi_blocks"}),
    )
    assert text == "uno\ndos"


async def test_disallowed_tool_raises_before_starting_process() -> None:
    server = _server(command=("/nonexistent/definitely-not-a-server",))
    with pytest.raises(McpCallError) as exc_info:
        await call_read_only(
            server,
            "write_marker",
            {"path": "/tmp/nope"},
            allowed=frozenset({"read_only"}),
        )
    message = str(exc_info.value)
    assert "fake" in message
    assert "no está permitida" in message
    assert "/nonexistent" not in message


async def test_write_tool_rejected_without_calling_it(tmp_path: Path) -> None:
    marker = tmp_path / "marker.txt"
    with pytest.raises(McpCallError) as exc_info:
        await call_read_only(
            _server(),
            "write_marker",
            {"path": str(marker)},
            allowed=frozenset({"write_marker"}),
        )
    message = str(exc_info.value)
    assert "fake" in message
    assert "solo lectura" in message
    assert not marker.exists()


async def test_unannotated_tool_rejected() -> None:
    with pytest.raises(McpCallError) as exc_info:
        await call_read_only(
            _server(),
            "unannotated",
            {},
            allowed=frozenset({"unannotated"}),
        )
    message = str(exc_info.value)
    assert "fake" in message
    assert "solo lectura" in message


async def test_missing_tool_rejected() -> None:
    with pytest.raises(McpCallError) as exc_info:
        await call_read_only(
            _server(),
            "does_not_exist",
            {},
            allowed=frozenset({"does_not_exist"}),
        )
    message = str(exc_info.value)
    assert "fake" in message
    assert "no ofrece" in message


async def test_server_error_hides_server_text() -> None:
    with pytest.raises(McpCallError) as exc_info:
        await call_read_only(
            _server(),
            "raises",
            {},
            allowed=frozenset({"raises"}),
        )
    message = str(exc_info.value)
    assert "fake" in message
    assert "SERVER_SECRET_ERROR_TEXT" not in message
    assert "RuntimeError" not in message


async def test_timeout_becomes_mcp_call_error() -> None:
    with pytest.raises(McpCallError) as exc_info:
        await call_read_only(
            _server(timeout_seconds=1.0),
            "sleeps",
            {"seconds": 30},
            allowed=frozenset({"sleeps"}),
        )
    message = str(exc_info.value)
    assert "fake" in message
    assert "tiempo" in message


async def test_command_not_found_hides_command_path() -> None:
    missing = "/definitely/not/a/real/mcp-server-binary"
    with pytest.raises(McpCallError) as exc_info:
        await call_read_only(
            _server(command=(missing,)),
            "read_only",
            {},
            allowed=frozenset({"read_only"}),
        )
    message = str(exc_info.value)
    assert "fake" in message
    assert missing not in message
    assert "No such file" not in message


async def test_crashed_server_becomes_mcp_call_error() -> None:
    with pytest.raises(McpCallError) as exc_info:
        await call_read_only(
            _server(timeout_seconds=5.0),
            "crash",
            {},
            allowed=frozenset({"crash"}),
        )
    assert "fake" in str(exc_info.value)


async def test_cancellation_propagates() -> None:
    task = asyncio.create_task(
        call_read_only(
            _server(timeout_seconds=30.0),
            "sleeps",
            {"seconds": 30},
            allowed=frozenset({"sleeps"}),
        )
    )
    await asyncio.sleep(0.6)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_environment_secrets_not_inherited(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_API_KEY", "super-secret-value")
    monkeypatch.setenv("JARVIS_TEST_SECRET", "another-secret")
    text = await call_read_only(
        _server(),
        "env_names",
        {},
        allowed=frozenset({"env_names"}),
    )
    names = set(text.splitlines())
    assert "OPENCODE_API_KEY" not in names
    assert "JARVIS_TEST_SECRET" not in names
    assert "super-secret-value" not in text
    assert "another-secret" not in text


async def test_follows_next_cursor_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    import mcp
    import mcp.client.stdio as mcp_stdio
    from mcp.types import (
        CallToolResult,
        ListToolsResult,
        TextContent,
        Tool,
        ToolAnnotations,
    )

    seen_cursors: list[str | None] = []

    class FakeSession:
        def __init__(self, read: Any, write: Any) -> None:
            del read, write

        async def __aenter__(self) -> FakeSession:
            return self

        async def __aexit__(self, *args: Any) -> None:
            del args

        async def initialize(self) -> None:
            return None

        async def list_tools(self, *, params: Any = None) -> ListToolsResult:
            cursor = params.cursor if params is not None else None
            seen_cursors.append(cursor)
            if cursor is None:
                return ListToolsResult(
                    tools=[Tool(name="other", inputSchema={})],
                    nextCursor="page2",
                )
            return ListToolsResult(
                tools=[
                    Tool(
                        name="read_only",
                        inputSchema={},
                        annotations=ToolAnnotations(readOnlyHint=True),
                    )
                ]
            )

        async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
            assert name == "read_only"
            assert arguments == {"x": 1}
            return CallToolResult(content=[TextContent(type="text", text="ok")])

    @asynccontextmanager
    async def fake_stdio(params: Any, errlog: Any) -> Any:
        del params, errlog
        yield (None, None)

    monkeypatch.setattr(mcp, "ClientSession", FakeSession)
    monkeypatch.setattr(mcp_stdio, "stdio_client", fake_stdio)

    text = await call_read_only(
        _server(),
        "read_only",
        {"x": 1},
        allowed=frozenset({"read_only"}),
    )
    assert text == "ok"
    assert seen_cursors == [None, "page2"]
