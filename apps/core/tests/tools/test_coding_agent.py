"""Tests for CodingAgentTool, CodingAgentStatusTool, and the job store."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins.coding_agent.backends import (
    ClaudeCodeBackend,
    OpenCodeBackend,
    get_backend,
)
from jarvis_core.tools.builtins.coding_agent.jobs import (
    CodingJob,
    get_job,
    new_job_id,
    register_job,
)
from jarvis_core.tools.builtins.coding_agent.tool import (
    CodingAgentArgs,
    CodingAgentStatusArgs,
    CodingAgentStatusTool,
    CodingAgentTool,
    ListCodingBackendsTool,
)

CTX = ToolContext()


# ── Job store ─────────────────────────────────────────────────────────────


def test_job_store_register_and_get() -> None:
    jid = new_job_id()
    job = CodingJob(job_id=jid, task="test", cli="claude", model=None, working_dir="/tmp")
    register_job(job)
    assert get_job(jid) is job


def test_job_to_dict_includes_required_keys() -> None:
    job = CodingJob(job_id="abc", task="t", cli="claude", model=None, working_dir="/tmp")
    d = job.to_dict()
    assert "job_id" in d
    assert "status" in d
    assert "working_dir" in d
    assert d["status"] == "running"


def test_job_output_truncated_in_to_dict() -> None:
    job = CodingJob(job_id="x", task="t", cli="claude", model=None, working_dir="/tmp")
    job.output = "a" * 5000
    d = job.to_dict()
    assert len(d["output"]) <= 3000  # type: ignore[arg-type]


# ── ClaudeCodeBackend ─────────────────────────────────────────────────────


def test_claude_backend_command_default_model() -> None:
    b = ClaudeCodeBackend()
    cmd = b.build_command("escribe un script", None, "/tmp")
    assert cmd[0] == "claude"
    assert "-p" in cmd
    assert ClaudeCodeBackend.DEFAULT_MODEL in cmd
    assert "escribe un script" in cmd


def test_claude_backend_command_custom_model() -> None:
    b = ClaudeCodeBackend()
    cmd = b.build_command("tarea", "claude-opus-4-7", "/tmp")
    assert "claude-opus-4-7" in cmd


def test_opencode_backend_command() -> None:
    b = OpenCodeBackend()
    cmd = b.build_command("tarea opencode", None, "/tmp")
    assert cmd[0] == "opencode"
    assert "tarea opencode" in cmd


def test_opencode_backend_command_with_model() -> None:
    b = OpenCodeBackend()
    cmd = b.build_command("tarea", "moonshotai/kimi-k2", "/tmp")
    assert "--model" in cmd
    assert "moonshotai/kimi-k2" in cmd


def test_get_backend_known() -> None:
    assert get_backend("claude") is not None
    assert get_backend("opencode") is not None


def test_get_backend_unknown() -> None:
    with pytest.raises(KeyError):
        get_backend("nonexistent")


# ── CodingAgentTool — availability check ─────────────────────────────────


async def test_coding_agent_raises_when_cli_unavailable() -> None:
    tool = CodingAgentTool()
    args = CodingAgentArgs(task="haz algo")
    with (
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.ClaudeCodeBackend.check_available",
            new_callable=AsyncMock,
            return_value=(False, "no encontrado"),
        ),
        pytest.raises(ToolError, match="no disponible"),
    ):
        await tool.execute(args, CTX)


async def test_coding_agent_starts_job_when_available(tmp_path: Path) -> None:
    tool = CodingAgentTool()
    args = CodingAgentArgs(task="haz algo en Python", working_dir=str(tmp_path))

    async def _fake_run(job: CodingJob, **_: Any) -> None:
        job.output = "done"
        job.status = "done"
        job.returncode = 0
        from datetime import datetime

        job.ended_at = datetime.now()

    with (
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.ClaudeCodeBackend.check_available",
            new_callable=AsyncMock,
            return_value=(True, "2.1.139"),
        ),
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.ClaudeCodeBackend.run",
            new_callable=AsyncMock,
            side_effect=_fake_run,
        ),
    ):
        result = await tool.execute(args, CTX)

    assert "job_id" in result
    assert result["status"] == "running"  # returns before bg task runs
    assert "coding_agent_status" in result["message"]

    # Background task eventually updates the job.
    await asyncio.sleep(0.05)
    job = get_job(result["job_id"])  # type: ignore[arg-type]
    assert job is not None


# ── CodingAgentTool — execution-tier model pinning (Router v2) ─────────────


def _tier_ctx(backend: str = "opencode", model: str = "qwen3.8-max") -> ToolContext:
    ctx = ToolContext()
    ctx.extras["execution_tier_backend"] = backend
    ctx.extras["execution_tier_model"] = model
    return ctx


async def test_coding_agent_pins_tier_model_when_llm_omits(tmp_path: Path) -> None:
    """A hard turn's execution tier pins the opencode model when the LLM gives none."""
    tool = CodingAgentTool()
    args = CodingAgentArgs(task="haz algo", cli="opencode", working_dir=str(tmp_path))
    with (
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.OpenCodeBackend.check_available",
            new_callable=AsyncMock,
            return_value=(True, "1.x"),
        ),
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.OpenCodeBackend.run",
            new_callable=AsyncMock,
        ),
    ):
        result = await tool.execute(args, _tier_ctx())
        # Let the background task run while the run() patch is still active.
        await asyncio.sleep(0.02)
    job = get_job(result["job_id"])  # type: ignore[arg-type]
    assert job is not None
    assert job.model == "qwen3.8-max"
    assert result["model"] == "qwen3.8-max"


async def test_coding_agent_llm_model_beats_tier(tmp_path: Path) -> None:
    """An explicit model in args wins over the execution tier."""
    tool = CodingAgentTool()
    args = CodingAgentArgs(
        task="haz algo", cli="opencode", model="kimi-k2.7-code", working_dir=str(tmp_path)
    )
    with (
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.OpenCodeBackend.check_available",
            new_callable=AsyncMock,
            return_value=(True, "1.x"),
        ),
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.OpenCodeBackend.run",
            new_callable=AsyncMock,
        ),
    ):
        result = await tool.execute(args, _tier_ctx())
        await asyncio.sleep(0.02)
    job = get_job(result["job_id"])  # type: ignore[arg-type]
    assert job is not None
    assert job.model == "kimi-k2.7-code"
    assert result["model"] == "kimi-k2.7-code"


async def test_coding_agent_tier_only_applies_to_matching_cli(tmp_path: Path) -> None:
    """A claude tier model must NOT leak into an opencode task (backend mismatch)."""
    tool = CodingAgentTool()
    args = CodingAgentArgs(task="haz algo", cli="claude", working_dir=str(tmp_path))
    with (
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.ClaudeCodeBackend.check_available",
            new_callable=AsyncMock,
            return_value=(True, "2.x"),
        ),
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.ClaudeCodeBackend.run",
            new_callable=AsyncMock,
        ),
    ):
        result = await tool.execute(args, _tier_ctx(backend="opencode", model="qwen3.8-max"))
        await asyncio.sleep(0.02)
    job = get_job(result["job_id"])  # type: ignore[arg-type]
    assert job is not None
    assert job.model is None  # tier backend opencode ≠ cli claude → no pin


# ── CodingAgentStatusTool ─────────────────────────────────────────────────


async def test_status_tool_not_found() -> None:
    tool = CodingAgentStatusTool()
    with pytest.raises(ToolError, match="no encontrado"):
        await tool.execute(CodingAgentStatusArgs(job_id="nonexistent_xyz"), CTX)


async def test_status_tool_found() -> None:
    jid = new_job_id()
    job = CodingJob(job_id=jid, task="t", cli="claude", model=None, working_dir="/tmp")
    register_job(job)
    tool = CodingAgentStatusTool()
    result = await tool.execute(CodingAgentStatusArgs(job_id=jid), CTX)
    assert result["job_id"] == jid
    assert result["status"] == "running"


# ── ListCodingBackendsTool ────────────────────────────────────────────────


async def test_list_backends_returns_both() -> None:
    tool = ListCodingBackendsTool()
    with (
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.ClaudeCodeBackend.check_available",
            new_callable=AsyncMock,
            return_value=(True, "2.1.x"),
        ),
        patch(
            "jarvis_core.tools.builtins.coding_agent.backends.OpenCodeBackend.check_available",
            new_callable=AsyncMock,
            return_value=(False, "no encontrado"),
        ),
    ):
        result = await tool.execute(tool.args_schema(), CTX)

    assert "claude" in result
    assert result["claude"]["available"] is True
    assert result["opencode"]["available"] is False
