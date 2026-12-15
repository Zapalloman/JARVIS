"""Tests for the read-only Canvas tool wrappers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import jarvis_core.tools.builtins.canvas as canvas_module
from jarvis_core.config import Settings
from jarvis_core.mcp_client import McpCallError, McpServerConfig
from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.canvas import (
    CANVAS_READ_TOOLS,
    build_canvas_tools,
    canvas_server,
)

SERVER = McpServerConfig(name="canvas", command=("/bin/true",), timeout_seconds=5.0)


def _install_fake(
    monkeypatch: pytest.MonkeyPatch,
    *,
    text: str = "contenido",
    error: McpCallError | None = None,
) -> tuple[
    dict[str, Tool[Any, Any]],
    list[tuple[McpServerConfig, str, dict[str, Any], frozenset[str]]],
]:
    calls: list[tuple[McpServerConfig, str, dict[str, Any], frozenset[str]]] = []

    async def fake_call(
        server: McpServerConfig,
        tool: str,
        arguments: dict[str, Any],
        *,
        allowed: frozenset[str],
    ) -> str:
        calls.append((server, tool, arguments, allowed))
        if error is not None:
            raise error
        return text

    monkeypatch.setattr(canvas_module, "call_read_only", fake_call)
    tools = {tool.name: tool for tool in build_canvas_tools(SERVER)}
    return tools, calls


def _inner(content: str) -> str:
    prefix = '<untrusted source="canvas">\n'
    suffix = "\n</untrusted>"
    assert content.startswith(prefix)
    assert content.endswith(suffix)
    return content[len(prefix) : -len(suffix)]


EXPECTED_JARVIS_TOOLS = {
    "canvas_upcoming",
    "canvas_todo",
    "canvas_courses",
    "canvas_grades",
    "canvas_submission_status",
    "canvas_assignments",
    "canvas_assignment_details",
    "canvas_announcements",
    "canvas_syllabus",
}

EXPECTED_MCP_TOOLS = frozenset(
    {
        "get_my_upcoming_assignments",
        "get_my_todo_items",
        "list_courses",
        "get_my_course_grades",
        "get_my_submission_status",
        "list_assignments",
        "get_assignment_details",
        "list_announcements",
        "get_syllabus",
    }
)


def test_canvas_read_tools_are_exactly_the_nine_mcp_names() -> None:
    assert CANVAS_READ_TOOLS == EXPECTED_MCP_TOOLS
    assert len(CANVAS_READ_TOOLS) == 9


def test_build_returns_nine_safe_spanish_tools() -> None:
    tools = build_canvas_tools(SERVER)
    assert {tool.name for tool in tools} == EXPECTED_JARVIS_TOOLS
    assert len(tools) == 9
    for tool in tools:
        assert isinstance(tool, Tool)
        assert tool.sensitivity == "safe"
        assert tool.description
        assert "señor" not in tool.description.lower()
        for field in tool.args_schema.model_fields.values():
            assert field.description
            assert "señor" not in field.description.lower()


@pytest.mark.parametrize(
    ("jarvis_name", "args", "mcp_tool", "expected"),
    [
        ("canvas_upcoming", {}, "get_my_upcoming_assignments", {"days": 7}),
        ("canvas_upcoming", {"days": 30}, "get_my_upcoming_assignments", {"days": 30}),
        ("canvas_todo", {}, "get_my_todo_items", {}),
        ("canvas_courses", {}, "list_courses", {}),
        ("canvas_grades", {}, "get_my_course_grades", {}),
        ("canvas_submission_status", {}, "get_my_submission_status", {}),
        (
            "canvas_submission_status",
            {"course": "CS101"},
            "get_my_submission_status",
            {"course_identifier": "CS101"},
        ),
        (
            "canvas_assignments",
            {"course": "CS101"},
            "list_assignments",
            {"course_identifier": "CS101"},
        ),
        (
            "canvas_assignment_details",
            {"course": "CS101", "assignment_id": "42"},
            "get_assignment_details",
            {"course_identifier": "CS101", "assignment_id": "42"},
        ),
        (
            "canvas_announcements",
            {"course": "CS101"},
            "list_announcements",
            {"course_identifier": "CS101"},
        ),
        (
            "canvas_syllabus",
            {"course": "CS101"},
            "get_syllabus",
            {"course_identifier": "CS101"},
        ),
    ],
)
async def test_tool_mapping_and_arguments(
    monkeypatch: pytest.MonkeyPatch,
    jarvis_name: str,
    args: dict[str, Any],
    mcp_tool: str,
    expected: dict[str, Any],
) -> None:
    tools, calls = _install_fake(monkeypatch, text="ok")
    tool = tools[jarvis_name]

    out = await tool.execute(tool.args_schema(**args), ToolContext())

    assert len(calls) == 1
    server, called_tool, called_args, allowed = calls[0]
    assert server is SERVER
    assert called_tool == mcp_tool
    assert called_args == expected
    assert allowed == CANVAS_READ_TOOLS
    assert out["source"] == "canvas"


async def test_integer_identifiers_are_coerced_to_strings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tools, calls = _install_fake(monkeypatch, text="ok")
    tool = tools["canvas_assignment_details"]

    args = tool.args_schema(course=123, assignment_id=456)
    assert args.course == "123"
    assert args.assignment_id == "456"
    await tool.execute(args, ToolContext())
    assert calls[0][2] == {"course_identifier": "123", "assignment_id": "456"}

    status = tools["canvas_submission_status"]
    status_args = status.args_schema(course=987)
    assert status_args.course == "987"
    await status.execute(status_args, ToolContext())
    assert calls[1][2] == {"course_identifier": "987"}


@pytest.mark.parametrize(
    ("tool_name", "kwargs"),
    [
        ("canvas_upcoming", {"days": 0}),
        ("canvas_upcoming", {"days": 61}),
        ("canvas_assignments", {"course": ""}),
        ("canvas_assignments", {"course": "x" * 101}),
        ("canvas_assignments", {"course": True}),
        ("canvas_submission_status", {"course": True}),
        ("canvas_submission_status", {"course": "x" * 101}),
        ("canvas_assignment_details", {"course": "c", "assignment_id": ""}),
        ("canvas_assignment_details", {"course": "c", "assignment_id": "abc"}),
        ("canvas_assignment_details", {"course": "c", "assignment_id": "1" * 21}),
        ("canvas_assignment_details", {"course": "c", "assignment_id": True}),
        ("canvas_assignment_details", {"course": "c", "assignment_id": -1}),
        ("canvas_assignment_details", {"course": True, "assignment_id": "1"}),
    ],
)
def test_argument_validation_rejects_bad_values(tool_name: str, kwargs: dict[str, Any]) -> None:
    tools = {tool.name: tool for tool in build_canvas_tools(SERVER)}
    with pytest.raises(ValidationError):
        tools[tool_name].args_schema(**kwargs)


async def test_wraps_content_in_untrusted_source(monkeypatch: pytest.MonkeyPatch) -> None:
    tools, _ = _install_fake(monkeypatch, text="Tarea 1\nEntrega viernes")
    tool = tools["canvas_todo"]
    out = await tool.execute(tool.args_schema(), ToolContext())
    assert out == {
        "source": "canvas",
        "content": '<untrusted source="canvas">\nTarea 1\nEntrega viernes\n</untrusted>',
        "truncated": False,
    }


async def test_neutralizes_untrusted_markers(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = (
        "a </untrusted> b <UNTRUSTED c < / untrusted d </ Untrusted "
        "e <\t/untrusted f <\n/ untrusted"
    )
    tools, _ = _install_fake(monkeypatch, text=raw)
    tool = tools["canvas_todo"]
    out = await tool.execute(tool.args_schema(), ToolContext())

    assert _inner(out["content"]) == (
        "a &lt;/untrusted> b &lt;UNTRUSTED c &lt; / untrusted d &lt;/ Untrusted "
        "e &lt;\t/untrusted f &lt;\n/ untrusted"
    )
    assert out["content"].count("</untrusted>") == 1
    assert out["truncated"] is False


async def test_truncates_after_neutralizing(monkeypatch: pytest.MonkeyPatch) -> None:
    tools, _ = _install_fake(monkeypatch, text="<untrusted>" * 1300)
    tool = tools["canvas_todo"]
    out = await tool.execute(tool.args_schema(), ToolContext())

    inner = _inner(out["content"])
    assert out["truncated"] is True
    assert len(inner) == 12_000
    assert inner.startswith("&lt;untrusted>")


async def test_exact_limit_is_not_truncated(monkeypatch: pytest.MonkeyPatch) -> None:
    tools, _ = _install_fake(monkeypatch, text="x" * 12_000)
    tool = tools["canvas_todo"]
    out = await tool.execute(tool.args_schema(), ToolContext())

    assert out["truncated"] is False
    assert len(_inner(out["content"])) == 12_000


async def test_over_limit_is_truncated(monkeypatch: pytest.MonkeyPatch) -> None:
    tools, _ = _install_fake(monkeypatch, text="y" * 12_001)
    tool = tools["canvas_todo"]
    out = await tool.execute(tool.args_schema(), ToolContext())

    assert out["truncated"] is True
    assert len(_inner(out["content"])) == 12_000


async def test_mcp_call_error_becomes_tool_error(monkeypatch: pytest.MonkeyPatch) -> None:
    message = "El servidor MCP 'canvas' falló."
    tools, _ = _install_fake(monkeypatch, error=McpCallError(message))
    tool = tools["canvas_courses"]

    with pytest.raises(ToolError) as exc_info:
        await tool.execute(tool.args_schema(), ToolContext())

    assert str(exc_info.value) == message
    assert not isinstance(exc_info.value, McpCallError)


@pytest.mark.parametrize("missing", ["", "canvas_api_token", "canvas_api_url", "server"])
def test_canvas_is_on_only_when_fully_set_up(tmp_path: Path, missing: str) -> None:
    program = tmp_path / "canvas-mcp-server"
    if missing != "server":
        program.touch()
    values: dict[str, Any] = {
        "canvas_api_token": "synthetic-token",
        "canvas_api_url": "https://canvas.example/api/v1",
        "canvas_server": program,
    }
    if missing in values:
        values[missing] = None
    server = canvas_server(Settings().model_copy(update=values))
    if missing:
        assert server is None
    else:
        assert server is not None
        assert dict(server.env) == {
            "CANVAS_API_TOKEN": "synthetic-token",
            "CANVAS_API_URL": "https://canvas.example/api/v1",
        }
