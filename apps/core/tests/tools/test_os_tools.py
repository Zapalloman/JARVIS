"""Tests for Phase 3a OS-control tools: ShellRunTool, FileReadTool, FileWriteTool, AppLaunchTool.

All subprocess calls are mocked — no real shell commands or processes execute.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins.app_launch import AppLaunchTool
from jarvis_core.tools.builtins.file_ops import FileReadTool, FileWriteTool, _resolve_safe
from jarvis_core.tools.builtins.shell import ShellRunTool

CTX = ToolContext()


# ── helpers ────────────────────────────────────────────────────────────────────


def _mock_proc(stdout: bytes = b"", stderr: bytes = b"", returncode: int = 0) -> MagicMock:
    proc = MagicMock()
    proc.returncode = returncode
    proc.communicate = AsyncMock(return_value=(stdout, stderr))
    proc.kill = MagicMock()
    return proc


# ── _resolve_safe ──────────────────────────────────────────────────────────────


def test_resolve_safe_simple(tmp_path: Path) -> None:
    result = _resolve_safe(tmp_path, "foo/bar.txt")
    assert result == tmp_path / "foo" / "bar.txt"


def test_resolve_safe_dotdot_raises(tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="resolves outside"):
        _resolve_safe(tmp_path, "../escape.txt")


def test_resolve_safe_absolute_raises(tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="resolves outside"):
        _resolve_safe(tmp_path, "/etc/passwd")


def test_resolve_safe_deep_dotdot_raises(tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="resolves outside"):
        _resolve_safe(tmp_path, "a/b/../../../../../../etc/passwd")


# ── ShellRunTool ───────────────────────────────────────────────────────────────


@pytest.fixture
def shell(tmp_path: Path) -> ShellRunTool:
    return ShellRunTool(workspace=tmp_path)


async def test_shell_runs_command(shell: ShellRunTool, tmp_path: Path) -> None:
    proc = _mock_proc(stdout=b"hello\n")
    with patch("asyncio.create_subprocess_shell", return_value=proc) as mock_shell:
        result = await shell.execute(ShellRunTool.args_schema(command="echo hello"), CTX)

    mock_shell.assert_called_once()
    call_kwargs = mock_shell.call_args.kwargs
    assert call_kwargs["cwd"] == tmp_path
    assert result["stdout"] == "hello\n"
    assert result["returncode"] == 0


async def test_shell_captures_stderr(shell: ShellRunTool) -> None:
    proc = _mock_proc(stderr=b"oops\n", returncode=1)
    with patch("asyncio.create_subprocess_shell", return_value=proc):
        result = await shell.execute(ShellRunTool.args_schema(command="fail"), CTX)
    assert result["stderr"] == "oops\n"
    assert result["returncode"] == 1


async def test_shell_timeout_raises(shell: ShellRunTool) -> None:
    proc = MagicMock()
    proc.kill = MagicMock()
    proc.communicate = AsyncMock(side_effect=TimeoutError())
    with (
        patch("asyncio.create_subprocess_shell", return_value=proc),
        pytest.raises(ToolError, match="timed out"),
    ):
        await shell.execute(ShellRunTool.args_schema(command="sleep 999", timeout=1), CTX)
    proc.kill.assert_called_once()


@pytest.mark.parametrize(
    "cmd",
    [
        "sudo rm -rf /",
        "sudo apt install foo",
        "mkfs.ext4 /dev/sda",
        "dd if=/dev/zero of=/dev/sda",
        "shred secrets.txt",
    ],
)
async def test_shell_blocked_commands(shell: ShellRunTool, cmd: str) -> None:
    with pytest.raises(ToolError, match="blocked by safety policy"):
        await shell.execute(ShellRunTool.args_schema(command=cmd), CTX)


async def test_shell_creates_workspace_if_missing(tmp_path: Path) -> None:
    ws = tmp_path / "new_workspace"
    assert not ws.exists()
    tool = ShellRunTool(workspace=ws)
    proc = _mock_proc()
    with patch("asyncio.create_subprocess_shell", return_value=proc):
        await tool.execute(ShellRunTool.args_schema(command="echo hi"), CTX)
    assert ws.exists()


# ── FileReadTool ───────────────────────────────────────────────────────────────


@pytest.fixture
def reader(tmp_path: Path) -> FileReadTool:
    return FileReadTool(workspace=tmp_path)


async def test_file_read_returns_content(reader: FileReadTool, tmp_path: Path) -> None:
    (tmp_path / "hello.txt").write_text("¡hola mundo!", encoding="utf-8")
    result = await reader.execute(FileReadTool.args_schema(path="hello.txt"), CTX)
    assert result["content"] == "¡hola mundo!"
    assert result["path"] == "hello.txt"


async def test_file_read_missing_file_raises(reader: FileReadTool) -> None:
    with pytest.raises(ToolError, match="not found"):
        await reader.execute(FileReadTool.args_schema(path="missing.txt"), CTX)


async def test_file_read_directory_raises(reader: FileReadTool, tmp_path: Path) -> None:
    (tmp_path / "subdir").mkdir()
    with pytest.raises(ToolError, match="not a file"):
        await reader.execute(FileReadTool.args_schema(path="subdir"), CTX)


async def test_file_read_path_traversal_raises(reader: FileReadTool) -> None:
    with pytest.raises(ToolError, match="resolves outside"):
        await reader.execute(FileReadTool.args_schema(path="../escape.txt"), CTX)


async def test_file_read_large_file_raises(reader: FileReadTool, tmp_path: Path) -> None:
    big = tmp_path / "big.bin"
    big.write_bytes(b"x" * 1_100_000)
    with pytest.raises(ToolError, match="too large"):
        await reader.execute(FileReadTool.args_schema(path="big.bin"), CTX)


# ── FileWriteTool ──────────────────────────────────────────────────────────────


@pytest.fixture
def writer(tmp_path: Path) -> FileWriteTool:
    return FileWriteTool(workspace=tmp_path)


async def test_file_write_creates_file(writer: FileWriteTool, tmp_path: Path) -> None:
    result = await writer.execute(FileWriteTool.args_schema(path="out.txt", content="hola"), CTX)
    assert (tmp_path / "out.txt").read_text() == "hola"
    assert result["bytes_written"] == 4
    assert result["mode"] == "overwrite"


async def test_file_write_overwrites(writer: FileWriteTool, tmp_path: Path) -> None:
    (tmp_path / "f.txt").write_text("old")
    await writer.execute(
        FileWriteTool.args_schema(path="f.txt", content="new", mode="overwrite"), CTX
    )
    assert (tmp_path / "f.txt").read_text() == "new"


async def test_file_write_append(writer: FileWriteTool, tmp_path: Path) -> None:
    (tmp_path / "f.txt").write_text("line1\n")
    await writer.execute(
        FileWriteTool.args_schema(path="f.txt", content="line2\n", mode="append"), CTX
    )
    assert (tmp_path / "f.txt").read_text() == "line1\nline2\n"


async def test_file_write_creates_parent_dirs(writer: FileWriteTool, tmp_path: Path) -> None:
    await writer.execute(FileWriteTool.args_schema(path="a/b/c.txt", content="deep"), CTX)
    assert (tmp_path / "a" / "b" / "c.txt").read_text() == "deep"


async def test_file_write_path_traversal_raises(writer: FileWriteTool) -> None:
    with pytest.raises(ToolError, match="resolves outside"):
        await writer.execute(FileWriteTool.args_schema(path="../evil.txt", content="x"), CTX)


# ── AppLaunchTool ──────────────────────────────────────────────────────────────


@pytest.fixture
def launcher() -> AppLaunchTool:
    return AppLaunchTool(allowed={"terminal", "calculator"})


async def test_app_launch_allowed(launcher: AppLaunchTool) -> None:
    proc = _mock_proc()
    proc.communicate = AsyncMock(side_effect=TimeoutError())  # app running — expected
    with patch("asyncio.create_subprocess_exec", return_value=proc):
        result = await launcher.execute(AppLaunchTool.args_schema(app="terminal"), CTX)
    assert result["launched"] == "terminal"


async def test_app_launch_not_allowed_raises(launcher: AppLaunchTool) -> None:
    with pytest.raises(ToolError, match="not in the allowed-apps list"):
        await launcher.execute(AppLaunchTool.args_schema(app="virus"), CTX)


async def test_app_launch_alias_case_insensitive(launcher: AppLaunchTool) -> None:
    proc = _mock_proc()
    proc.communicate = AsyncMock(side_effect=TimeoutError())
    with patch("asyncio.create_subprocess_exec", return_value=proc):
        result = await launcher.execute(AppLaunchTool.args_schema(app="Terminal"), CTX)
    assert result["launched"] == "terminal"


async def test_app_launch_nonzero_exit_raises(launcher: AppLaunchTool) -> None:
    proc = _mock_proc(stderr=b"not found", returncode=127)
    with (
        patch("asyncio.create_subprocess_exec", return_value=proc),
        pytest.raises(ToolError, match="exited with code 127"),
    ):
        await launcher.execute(AppLaunchTool.args_schema(app="calculator"), CTX)


async def test_app_launch_extra_map(tmp_path: Path) -> None:
    tool = AppLaunchTool(
        allowed={"mytool"},
        extra_map={"mytool": ["echo", "launched"]},
    )
    proc = _mock_proc(stdout=b"launched\n")
    with patch("asyncio.create_subprocess_exec", return_value=proc):
        result = await tool.execute(AppLaunchTool.args_schema(app="mytool"), CTX)
    assert result["launched"] == "mytool"
    assert result["command"] == ["echo", "launched"]


async def test_app_launch_no_command_mapping_raises() -> None:
    tool = AppLaunchTool(allowed={"mystery"})  # allowed but not in _COMMAND_MAP
    with pytest.raises(ToolError, match="No command mapping"):
        await tool.execute(AppLaunchTool.args_schema(app="mystery"), CTX)


def test_mac_overrides_contain_expected_aliases_and_use_open() -> None:
    from jarvis_core.tools.builtins.app_launch import _MAC_OVERRIDES

    # Core aliases that must be present on macOS (open -a / URL scheme)
    expected = {
        "terminal": ["open", "-a", "Terminal"],
        "finder": ["open", "."],
        "calendar": ["open", "-a", "Calendar"],
        "mail": ["open", "-a", "Mail"],
        "preview": ["open", "-a", "Preview"],
        "settings": ["open", "x-apple.systempreferences:"],
        "system-settings": ["open", "x-apple.systempreferences:"],
    }
    for alias, cmd in expected.items():
        assert alias in _MAC_OVERRIDES, f"missing alias {alias!r} in _MAC_OVERRIDES"
        assert _MAC_OVERRIDES[alias] == cmd


def test_mac_overrides_uses_open_not_xdg() -> None:
    from jarvis_core.tools.builtins.app_launch import _MAC_OVERRIDES

    for alias, cmd in _MAC_OVERRIDES.items():
        assert cmd[0] == "open", f"{alias!r} should use macOS open, got {cmd}"
        assert "xdg-open" not in cmd and "gnome-calculator" not in cmd


async def test_app_launch_mac_aliases_execute_with_open() -> None:
    # Validate that the macOS aliases actually dispatch to `open` commands
    # (mocked subprocess — no real app is launched).
    tool = AppLaunchTool(
        allowed={"calendar", "mail", "settings", "preview", "finder", "activity-monitor"}
    )
    for alias in ["calendar", "mail", "settings", "preview", "finder", "activity-monitor"]:
        proc = _mock_proc()
        proc.communicate = AsyncMock(side_effect=TimeoutError())
        with patch("asyncio.create_subprocess_exec", return_value=proc) as mock_exec:
            result = await tool.execute(AppLaunchTool.args_schema(app=alias), CTX)
        assert result["launched"] == alias
        assert mock_exec.call_args[0][0] == "open"


# ── dispatcher integration ─────────────────────────────────────────────────────


async def test_shell_tool_registered_in_dispatcher(tmp_path: Path) -> None:
    from jarvis_core.tools.dispatcher import ToolDispatcher

    d = ToolDispatcher()
    d.register(ShellRunTool(workspace=tmp_path))
    proc = _mock_proc(stdout=b"ok\n")
    with patch("asyncio.create_subprocess_shell", return_value=proc):
        result: dict[str, Any] = await d.dispatch(
            "shell_run",
            {"command": "echo ok"},
            ToolContext(),
            consent_granted=True,
        )
    assert result["stdout"] == "ok\n"


async def test_file_read_registered_in_dispatcher(tmp_path: Path) -> None:
    from jarvis_core.tools.dispatcher import ToolDispatcher

    (tmp_path / "greet.txt").write_text("hola")
    d = ToolDispatcher()
    d.register(FileReadTool(workspace=tmp_path))
    result: dict[str, Any] = await d.dispatch("file_read", {"path": "greet.txt"}, ToolContext())
    assert result["content"] == "hola"
