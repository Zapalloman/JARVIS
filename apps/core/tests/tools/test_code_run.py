"""Tests for CodeRunTool and DockerCodeRunner."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins.code_run.runner import (
    LANGUAGE_CONFIG,
    DockerCodeRunner,
    RunResult,
)
from jarvis_core.tools.builtins.code_run.tool import CodeRunArgs, CodeRunTool

CTX = ToolContext()


# ── RunResult ──────────────────────────────────────────────────────────────


def test_run_result_success() -> None:
    assert RunResult(output="ok", exit_code=0, timed_out=False).success is True


def test_run_result_nonzero_exit() -> None:
    assert RunResult(output="", exit_code=1, timed_out=False).success is False


def test_run_result_timed_out() -> None:
    assert RunResult(output="", exit_code=0, timed_out=True).success is False


# ── DockerCodeRunner.build_command ─────────────────────────────────────────


def test_build_command_includes_security_flags() -> None:
    r = DockerCodeRunner()
    cmd = r.build_command("python:3.12-slim", ["python"])
    assert cmd[0] == "docker"
    assert "run" in cmd
    assert "--network" in cmd
    assert "none" in cmd
    assert "--memory" in cmd
    assert "256m" in cmd
    assert "--pids-limit" in cmd
    assert "64" in cmd


def test_build_command_python() -> None:
    r = DockerCodeRunner()
    image, entrypoint = LANGUAGE_CONFIG["python"]
    cmd = r.build_command(image, entrypoint)
    assert "python:3.12-slim" in cmd
    assert "python" in cmd


def test_build_command_javascript() -> None:
    r = DockerCodeRunner()
    image, entrypoint = LANGUAGE_CONFIG["javascript"]
    cmd = r.build_command(image, entrypoint)
    assert "node:20-alpine" in cmd
    assert "node" in cmd


def test_build_command_bash() -> None:
    r = DockerCodeRunner()
    image, entrypoint = LANGUAGE_CONFIG["bash"]
    cmd = r.build_command(image, entrypoint)
    assert "python:3.12-slim" in cmd
    assert "bash" in cmd


def test_all_languages_have_config() -> None:
    for lang in ("python", "bash", "javascript"):
        assert lang in LANGUAGE_CONFIG
        image, cmd = LANGUAGE_CONFIG[lang]
        assert image
        assert cmd


# ── CodeRunTool ────────────────────────────────────────────────────────────


async def test_raises_when_docker_unavailable() -> None:
    tool = CodeRunTool()
    args = CodeRunArgs(code="print(1)", language="python")
    with (
        patch(
            "jarvis_core.tools.builtins.code_run.tool._runner.check_available",
            new_callable=AsyncMock,
            return_value=(False, "docker not found"),
        ),
        pytest.raises(ToolError, match="Docker no disponible"),
    ):
        await tool.execute(args, CTX)


async def test_returns_output_on_success() -> None:
    tool = CodeRunTool()
    args = CodeRunArgs(code="print('hello')", language="python")
    with (
        patch(
            "jarvis_core.tools.builtins.code_run.tool._runner.check_available",
            new_callable=AsyncMock,
            return_value=(True, "Docker 27.0"),
        ),
        patch(
            "jarvis_core.tools.builtins.code_run.tool._runner.run",
            new_callable=AsyncMock,
            return_value=RunResult(output="hello\n", exit_code=0, timed_out=False),
        ),
    ):
        result = await tool.execute(args, CTX)

    assert result["output"] == "hello\n"
    assert result["exit_code"] == 0
    assert result["success"] is True
    assert result["timed_out"] is False
    assert result["language"] == "python"


async def test_returns_timeout_result() -> None:
    tool = CodeRunTool()
    args = CodeRunArgs(code="import time; time.sleep(100)", language="python")
    with (
        patch(
            "jarvis_core.tools.builtins.code_run.tool._runner.check_available",
            new_callable=AsyncMock,
            return_value=(True, "Docker 27.0"),
        ),
        patch(
            "jarvis_core.tools.builtins.code_run.tool._runner.run",
            new_callable=AsyncMock,
            return_value=RunResult(
                output="[timeout: contenedor terminado después de 30s]",
                exit_code=-1,
                timed_out=True,
            ),
        ),
    ):
        result = await tool.execute(args, CTX)

    assert result["timed_out"] is True
    assert result["success"] is False


async def test_returns_nonzero_exit() -> None:
    tool = CodeRunTool()
    args = CodeRunArgs(code="exit 1", language="bash")
    with (
        patch(
            "jarvis_core.tools.builtins.code_run.tool._runner.check_available",
            new_callable=AsyncMock,
            return_value=(True, "Docker 27.0"),
        ),
        patch(
            "jarvis_core.tools.builtins.code_run.tool._runner.run",
            new_callable=AsyncMock,
            return_value=RunResult(output="", exit_code=1, timed_out=False),
        ),
    ):
        result = await tool.execute(args, CTX)

    assert result["exit_code"] == 1
    assert result["success"] is False


async def test_javascript_language_passed_to_runner() -> None:
    tool = CodeRunTool()
    args = CodeRunArgs(code="console.log(2+2)", language="javascript")
    mock_run = AsyncMock(return_value=RunResult(output="4\n", exit_code=0, timed_out=False))
    with (
        patch(
            "jarvis_core.tools.builtins.code_run.tool._runner.check_available",
            new_callable=AsyncMock,
            return_value=(True, "Docker 27.0"),
        ),
        patch("jarvis_core.tools.builtins.code_run.tool._runner.run", mock_run),
    ):
        result = await tool.execute(args, CTX)

    mock_run.assert_called_once_with("javascript", "console.log(2+2)", run_timeout=30)
    assert result["output"] == "4\n"


async def test_custom_timeout_forwarded() -> None:
    tool = CodeRunTool()
    args = CodeRunArgs(code="echo hi", language="bash", timeout=10)
    mock_run = AsyncMock(return_value=RunResult(output="hi\n", exit_code=0, timed_out=False))
    with (
        patch(
            "jarvis_core.tools.builtins.code_run.tool._runner.check_available",
            new_callable=AsyncMock,
            return_value=(True, "Docker 27.0"),
        ),
        patch("jarvis_core.tools.builtins.code_run.tool._runner.run", mock_run),
    ):
        await tool.execute(args, CTX)

    mock_run.assert_called_once_with("bash", "echo hi", run_timeout=10)
