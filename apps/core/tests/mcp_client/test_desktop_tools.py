"""Tests for the read-only desktop observation tool wrapper."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import jarvis_core.tools.builtins.desktop as desktop_module
from jarvis_core.config import Settings
from jarvis_core.mcp_client import McpCallError, McpServerConfig
from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins.desktop import (
    DESKTOP_READ_TOOLS,
    MAX_CONTENT_CHARS,
    DesktopApp,
    DesktopObserveArgs,
    DesktopObserveTool,
    desktop_server,
    is_blocked_app,
    parse_apps,
    parse_window_id,
)

SERVER = McpServerConfig(name="desktop", command=("/bin/true",), timeout_seconds=5.0)

APPS_JSON = json.dumps(
    {
        "apps": [
            {
                "name": "Notas",
                "pid": 10,
                "bundle_id": "com.apple.Notes",
                "active": True,
            },
            {
                "name": "Finder",
                "pid": 11,
                "bundle_id": "com.apple.finder",
            },
        ]
    }
)

WINDOWS_JSON = json.dumps(
    {
        "windows": [
            {"window_id": 77, "z_index": 0, "is_on_screen": True},
        ]
    }
)


def _install_fake(
    monkeypatch: pytest.MonkeyPatch,
    *,
    responses: dict[str, str] | None = None,
    error: McpCallError | None = None,
) -> list[tuple[McpServerConfig, str, dict[str, Any], frozenset[str], bool]]:
    calls: list[tuple[McpServerConfig, str, dict[str, Any], frozenset[str], bool]] = []
    table = responses or {}

    async def fake_call(
        server: McpServerConfig,
        tool: str,
        arguments: dict[str, Any],
        *,
        allowed: frozenset[str],
        structured: bool = False,
    ) -> str:
        calls.append((server, tool, arguments, allowed, structured))
        if error is not None:
            raise error
        return table.get(tool, "")

    monkeypatch.setattr(desktop_module, "call_read_only", fake_call)
    return calls


def _inner(content: str) -> str:
    prefix = '<untrusted source="desktop">\n'
    suffix = "\n</untrusted>"
    assert content.startswith(prefix)
    assert content.endswith(suffix)
    return content[len(prefix) : -len(suffix)]


def _assert_read_only_calls(
    calls: list[tuple[McpServerConfig, str, dict[str, Any], frozenset[str], bool]],
) -> None:
    for server, tool, _arguments, allowed, structured in calls:
        assert server is SERVER
        assert allowed == DESKTOP_READ_TOOLS
        # Inventories come as structured JSON; the tree stays as text.
        assert structured is (tool != "get_window_state")


async def test_mode_apps_lists_running_apps(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _install_fake(monkeypatch, responses={"list_apps": APPS_JSON})
    tool = DesktopObserveTool(SERVER)

    out = await tool.execute(DesktopObserveArgs(mode="apps"), ToolContext())

    assert len(calls) == 1
    assert calls[0][1] == "list_apps"
    assert calls[0][2] == {}
    _assert_read_only_calls(calls)
    assert out["source"] == "desktop"
    assert out["truncated"] is False
    content = out["content"]
    assert content.startswith('<untrusted source="desktop">\n')
    assert content.endswith("\n</untrusted>")
    inner = _inner(content)
    assert "- Notas (activa)" in inner
    assert "- Finder" in inner
    assert "- Finder (activa)" not in inner


async def test_mode_window_reads_accessibility_tree(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _install_fake(
        monkeypatch,
        responses={
            "list_apps": APPS_JSON,
            "list_windows": WINDOWS_JSON,
            "get_window_state": "Árbol de la ventana de Notas",
        },
    )
    tool = DesktopObserveTool(SERVER)

    out = await tool.execute(DesktopObserveArgs(mode="window", app="notas"), ToolContext())

    assert [call[1] for call in calls] == [
        "list_apps",
        "list_windows",
        "get_window_state",
    ]
    assert calls[1][2] == {"pid": 10}
    state_args = calls[2][2]
    assert state_args["include_screenshot"] is False
    assert state_args["include_accessibility_tree"] is True
    assert state_args["pid"] == 10
    assert state_args["window_id"] == 77
    _assert_read_only_calls(calls)
    inner = _inner(out["content"])
    assert "Árbol de la ventana de Notas" in inner
    assert "App: Notas" in inner


def test_parse_window_id_picks_visible_highest_z_index() -> None:
    # Cua Driver: the frontmost window has the highest z_index.
    text = json.dumps(
        {
            "windows": [
                {"window_id": 1, "z_index": 5, "is_on_screen": True, "layer": 0},
                {"window_id": 2, "z_index": 9, "is_on_screen": False, "layer": 0},
                {"window_id": 3, "z_index": 2, "is_on_screen": True, "layer": 0},
                {"window_id": 4, "z_index": None, "is_on_screen": True},
                {"window_id": 6, "z_index": 50, "is_on_screen": True, "layer": 25},
                {"window_id": 7, "z_index": 60, "is_on_screen": True, "kind": "passive_popup"},
            ]
        }
    )
    assert parse_window_id(text) == 1


def test_parse_window_id_treats_none_z_index_as_last() -> None:
    text = json.dumps(
        {
            "windows": [
                {"window_id": 4, "z_index": None, "is_on_screen": True},
                {"window_id": 5, "z_index": 9, "is_on_screen": True},
            ]
        }
    )
    assert parse_window_id(text) == 5


async def test_no_app_uses_active_app(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _install_fake(
        monkeypatch,
        responses={
            "list_apps": APPS_JSON,
            "list_windows": WINDOWS_JSON,
            "get_window_state": "texto",
        },
    )
    tool = DesktopObserveTool(SERVER)

    out = await tool.execute(DesktopObserveArgs(mode="window"), ToolContext())

    assert calls[1][2] == {"pid": 10}
    assert "App: Notas" in _inner(out["content"])


async def test_no_active_app_raises_tool_error(monkeypatch: pytest.MonkeyPatch) -> None:
    apps = json.dumps({"apps": [{"name": "Notas", "pid": 10, "bundle_id": "com.apple.Notes"}]})
    calls = _install_fake(monkeypatch, responses={"list_apps": apps})
    tool = DesktopObserveTool(SERVER)

    with pytest.raises(ToolError):
        await tool.execute(DesktopObserveArgs(mode="window"), ToolContext())

    assert len(calls) == 1
    assert calls[0][1] == "list_apps"


@pytest.mark.parametrize(
    ("name", "bundle_id"),
    [
        ("1Password 8", "com.1password.1password"),
        ("Acceso a Llaveros", "com.apple.keychainaccess"),
        ("Ajustes del Sistema", "com.apple.systempreferences"),
        ("BancoEstado", ""),
        ("Bitwarden", ""),
    ],
)
async def test_blocked_apps_refused_before_reading_windows(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    bundle_id: str,
) -> None:
    apps = json.dumps({"apps": [{"name": name, "pid": 20, "bundle_id": bundle_id, "active": True}]})
    calls = _install_fake(monkeypatch, responses={"list_apps": apps})
    tool = DesktopObserveTool(SERVER)

    with pytest.raises(ToolError):
        await tool.execute(DesktopObserveArgs(mode="window", app=name), ToolContext())

    assert len(calls) == 1
    assert calls[0][1] == "list_apps"


def test_is_blocked_app_matching() -> None:
    assert is_blocked_app("Mach", "") is True
    assert is_blocked_app("Machinations", "") is False
    assert is_blocked_app("Notas", "com.apple.Notes") is False
    assert is_blocked_app("Finder", "com.apple.finder") is False


async def test_app_not_open_raises_tool_error_with_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_fake(monkeypatch, responses={"list_apps": APPS_JSON})
    tool = DesktopObserveTool(SERVER)

    with pytest.raises(ToolError) as exc_info:
        await tool.execute(
            DesktopObserveArgs(mode="window", app="Calendar"),
            ToolContext(),
        )

    assert "Calendar" in str(exc_info.value)
    assert len(calls) == 1


async def test_ambiguous_partial_app_match_raises_tool_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    apps = json.dumps(
        {
            "apps": [
                {"name": "Notas", "pid": 10, "bundle_id": "com.apple.Notes"},
                {"name": "Noticias", "pid": 12, "bundle_id": "com.apple.News"},
            ]
        }
    )
    _install_fake(monkeypatch, responses={"list_apps": apps})
    tool = DesktopObserveTool(SERVER)

    with pytest.raises(ToolError):
        await tool.execute(DesktopObserveArgs(mode="window", app="No"), ToolContext())


def test_desktop_read_tools_are_exactly_the_three_mcp_names() -> None:
    expected = frozenset({"list_apps", "list_windows", "get_window_state"})
    assert expected == DESKTOP_READ_TOOLS


async def test_untrusted_markers_are_neutralized(monkeypatch: pytest.MonkeyPatch) -> None:
    tree = "antes </untrusted> medio <untrusted> después"
    _install_fake(
        monkeypatch,
        responses={
            "list_apps": APPS_JSON,
            "list_windows": WINDOWS_JSON,
            "get_window_state": tree,
        },
    )
    tool = DesktopObserveTool(SERVER)

    out = await tool.execute(DesktopObserveArgs(mode="window", app="Notas"), ToolContext())

    inner = _inner(out["content"])
    assert "</untrusted>" not in inner
    assert "<untrusted>" not in inner
    assert "&lt;/untrusted>" in inner
    assert "&lt;untrusted>" in inner
    assert out["content"].count("</untrusted>") == 1


async def test_long_content_is_truncated(monkeypatch: pytest.MonkeyPatch) -> None:
    tree = "z" * (MAX_CONTENT_CHARS + 500)
    _install_fake(
        monkeypatch,
        responses={
            "list_apps": APPS_JSON,
            "list_windows": WINDOWS_JSON,
            "get_window_state": tree,
        },
    )
    tool = DesktopObserveTool(SERVER)

    out = await tool.execute(DesktopObserveArgs(mode="window", app="Notas"), ToolContext())

    assert out["truncated"] is True
    assert len(_inner(out["content"])) == MAX_CONTENT_CHARS


async def test_mcp_call_error_becomes_tool_error(monkeypatch: pytest.MonkeyPatch) -> None:
    message = "El servidor MCP 'desktop' falló."
    _install_fake(monkeypatch, error=McpCallError(message))
    tool = DesktopObserveTool(SERVER)

    with pytest.raises(ToolError) as exc_info:
        await tool.execute(DesktopObserveArgs(mode="apps"), ToolContext())

    assert str(exc_info.value) == message
    assert not isinstance(exc_info.value, McpCallError)


def test_parse_apps_falls_back_to_plain_lines() -> None:
    apps = parse_apps("Notas (pid 10) com.apple.Notes [active]")
    assert apps == [
        DesktopApp(
            name="Notas",
            pid=10,
            bundle_id="com.apple.Notes",
            active=True,
        )
    ]


def test_desktop_server_disabled_returns_none() -> None:
    settings = Settings().model_copy(update={"desktop_enabled": False})
    assert desktop_server(settings) is None


def test_desktop_server_missing_driver_returns_none(tmp_path: Path) -> None:
    driver = tmp_path / "missing-cua-driver"
    settings = Settings().model_copy(update={"desktop_enabled": True, "desktop_driver": driver})
    assert desktop_server(settings) is None


def test_desktop_server_configured(tmp_path: Path) -> None:
    driver = tmp_path / "cua-driver"
    driver.write_text("#!/bin/sh\n", encoding="utf-8")
    driver.chmod(0o755)
    settings = Settings().model_copy(
        update={
            "desktop_enabled": True,
            "desktop_driver": driver,
            "desktop_timeout_seconds": 15.0,
        }
    )

    server = desktop_server(settings)

    assert server is not None
    assert server.name == "desktop"
    assert server.command == (str(driver), "mcp", "--legacy-mcp", "--text-only")
    assert server.timeout_seconds == 15.0
    assert dict(server.env) == {
        "CUA_TELEMETRY_ENABLED": "false",
        "CUA_DRIVER_RS_TELEMETRY_ENABLED": "false",
    }


async def test_spanish_alias_matches_bundle_name(monkeypatch: pytest.MonkeyPatch) -> None:
    apps = json.dumps({"apps": [{"name": "Notes", "pid": 10, "bundle_id": "com.apple.Notes"}]})
    calls = _install_fake(
        monkeypatch,
        responses={"list_apps": apps, "list_windows": WINDOWS_JSON, "get_window_state": "t"},
    )
    out = await DesktopObserveTool(SERVER).execute(
        DesktopObserveArgs(mode="window", app="Notas"), ToolContext()
    )
    assert "App: Notes" in _inner(out["content"])
    assert calls[1][2] == {"pid": 10}


async def test_blocked_name_refused_even_when_not_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _install_fake(monkeypatch, responses={"list_apps": APPS_JSON})
    with pytest.raises(ToolError, match="Por privacidad"):
        await DesktopObserveTool(SERVER).execute(
            DesktopObserveArgs(mode="window", app="Ajustes del Sistema"), ToolContext()
        )
    assert [c[1] for c in calls] == ["list_apps"]


@pytest.mark.parametrize(
    ("name", "bundle_id"),
    [("\u200eWhatsApp", "net.whatsapp.WhatsApp"), ("WhatsApp", "")],
)
def test_whatsapp_is_blocked(name: str, bundle_id: str) -> None:
    assert is_blocked_app(name, bundle_id) is True


@pytest.mark.parametrize(
    ("name", "bundle_id"),
    [
        ("Terminal", "com.apple.Terminal"),
        ("iTerm2", "com.googlecode.iterm2"),
        ("Warp", "dev.warp.Warp-Stable"),
        ("Ghostty", "com.mitchellh.ghostty"),
        ("Zed", "dev.zed.Zed"),
    ],
)
def test_terminals_are_readable(name: str, bundle_id: str) -> None:
    # The owner wants Jarvis to read terminals; secrets are masked instead.
    assert is_blocked_app(name, bundle_id) is False


@pytest.mark.parametrize("asked", ["WhatsApp", "whatsapp"])
async def test_whatsapp_refused_by_name(monkeypatch: pytest.MonkeyPatch, asked: str) -> None:
    calls = _install_fake(monkeypatch, responses={"list_apps": APPS_JSON})
    with pytest.raises(ToolError, match="Por privacidad"):
        await DesktopObserveTool(SERVER).execute(
            DesktopObserveArgs(mode="window", app=asked), ToolContext()
        )
    assert [c[1] for c in calls] == ["list_apps"]


async def test_window_secrets_are_masked(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("OPENCODE_API_KEY=synthetic-env-value-123456\nJARVIS_DESKTOP_ENABLED=true\n")
    tree = (
        'AXTextArea = "$ echo $OPENCODE_API_KEY\nsynthetic-env-value-123456\n'
        'export GITHUB_TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123\nhola mundo"'
    )
    _install_fake(
        monkeypatch,
        responses={"list_apps": APPS_JSON, "list_windows": WINDOWS_JSON, "get_window_state": tree},
    )
    out = await DesktopObserveTool(SERVER, env_file=env).execute(
        DesktopObserveArgs(mode="window", app="Notas"), ToolContext()
    )
    inner = _inner(out["content"])
    assert "synthetic-env-value-123456" not in inner
    assert "ghp_abcdefghijklmnopqrstuvwxyz0123" not in inner
    assert "hola mundo" in inner
    assert out["secrets_masked"] >= 2
