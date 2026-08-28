"""CodingAgentTool — delegate long coding tasks to a CLI coding agent.

Two tools:

``coding_agent``
    Launches a coding CLI (claude or opencode) in the background for a
    multi-step project.  Returns a job ID immediately so the user can keep
    chatting.  Sensitivity = confirm (the CLI will write files).

``coding_agent_status``
    Checks the status of a running or finished job.  Sensitivity = safe.

Architecture:
  - ``execute()`` creates a ``CodingJob``, registers it in the module-level
    job store, then spawns an asyncio background task that runs the subprocess.
  - The asyncio task runs in the same event loop as the TUI/orchestrator, so
    the main conversation is never blocked.
  - Tool errors (bad CLI, timeout) are captured in the job; the user can check
    status and recover without crashing the turn.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.coding_agent.backends import BACKENDS, get_backend
from jarvis_core.tools.builtins.coding_agent.jobs import (
    CodingJob,
    get_job,
    new_job_id,
    register_job,
)

_log = logging.getLogger(__name__)

_DEFAULT_WORKDIR = "~/jarvis-projects"
_DEFAULT_CLI = "claude"


# ── Args schemas ─────────────────────────────────────────────────────────


class CodingAgentArgs(BaseModel):
    task: str = Field(
        description=(
            "Natural language description of the coding project or task. "
            "Be specific: include language, framework, requirements, and expected output."
        )
    )
    working_dir: str = Field(
        default=_DEFAULT_WORKDIR,
        description=(
            "Directory where the agent will create files.  "
            "Relative paths are expanded from the user's home dir.  "
            "Created automatically if it does not exist."
        ),
    )
    cli: Literal["claude", "opencode"] = Field(
        default="claude",
        description=(
            "'claude' uses Claude Code CLI (default, recommended for most tasks).  "
            "'opencode' uses OpenCode CLI (useful when configured with Kimi K2.6 "
            "or another model via opencode providers)."
        ),
    )
    model: str | None = Field(
        default=None,
        description=(
            "Optional model override passed to the CLI.  "
            "For 'claude': model ID like 'claude-haiku-4-5-20251001' or "
            "'claude-sonnet-4-6'.  Default is haiku (fast + cheap).  "
            "For 'opencode': model ID as configured in opencode providers."
        ),
    )


class CodingAgentStatusArgs(BaseModel):
    job_id: str = Field(description="Job ID returned by coding_agent.")


# ── Tools ─────────────────────────────────────────────────────────────────


class CodingAgentTool(Tool[CodingAgentArgs, dict[str, Any]]):
    """Delegate a coding project to a CLI coding agent running in the background.

    Use this for:
    - Multi-file projects (apps, scripts with dependencies, refactors).
    - Tasks that take more than a few seconds (more than one LLM call).
    - When the user asks explicitly to use Claude Code or OpenCode.

    Do NOT use for simple one-off snippets — the shell_run tool or inline
    code generation is faster for those.

    Returns a job_id immediately.  The agent runs in the background while
    the conversation continues.  Use coding_agent_status to check progress.
    """

    name = "coding_agent"
    description = (
        "Start a long-running coding project using a CLI coding agent "
        "(claude or opencode). Runs in the background — returns a job ID "
        "immediately. Use coding_agent_status to check progress or get output."
    )
    args_schema = CodingAgentArgs
    sensitivity = "confirm"

    async def execute(self, args: CodingAgentArgs, ctx: ToolContext) -> dict[str, Any]:
        backend = get_backend(args.cli)

        # Verify the CLI is reachable before committing.
        available, diag = await backend.check_available()
        if not available:
            raise ToolError(
                f"CLI de código '{args.cli}' no disponible: {diag}.  "
                "Verifica que esté instalado y en PATH."
            )

        # Router v2 execution tier (injected by the orchestrator): when the LLM
        # omits a model, pin the turn's difficulty model for the matching CLI so
        # a hard coding task doesn't fall to the backend's unpinned default.
        tier_backend = ctx.extras.get("execution_tier_backend")
        tier_model = ctx.extras.get("execution_tier_model")
        model = args.model
        if model is None and tier_backend == args.cli and tier_model:
            model = str(tier_model)
            _log.info(
                "coding_agent: pinned execution-tier model %s for cli=%s", model, args.cli
            )

        working_dir = str(Path(args.working_dir).expanduser().resolve())  # noqa: ASYNC240 - pre-existing
        job_id = new_job_id()
        job = CodingJob(
            job_id=job_id,
            task=args.task,
            cli=args.cli,
            model=model,
            working_dir=working_dir,
        )
        register_job(job)

        # Launch background asyncio task.  The task updates job.status when done.
        async def _run() -> None:
            await backend.run(job)

        bg = asyncio.ensure_future(_run())
        job.attach_task(bg)

        return {
            "job_id": job_id,
            "status": "running",
            "cli": args.cli,
            "model": model or f"{args.cli}-default",
            "working_dir": working_dir,
            "message": (
                f"Agente de código iniciado (job {job_id}).  "
                f"Está trabajando en segundo plano.  "
                f"Puedes seguir chateando.  "
                f"Usa coding_agent_status(job_id='{job_id}') para ver el progreso."
            ),
        }


class CodingAgentStatusTool(Tool[CodingAgentStatusArgs, dict[str, Any]]):
    """Check the status and output of a background coding-agent job.

    Returns: status (running/done/error), elapsed time, partial or full output,
    working directory, and exit code when finished.
    """

    name = "coding_agent_status"
    description = (
        "Check the status of a running or finished coding-agent job.  "
        "Returns status, elapsed time, and captured output."
    )
    args_schema = CodingAgentStatusArgs
    sensitivity = "safe"

    async def execute(self, args: CodingAgentStatusArgs, ctx: ToolContext) -> dict[str, Any]:
        job = get_job(args.job_id)
        if job is None:
            raise ToolError(
                f"Job '{args.job_id}' no encontrado.  "
                "Verifica el job_id retornado por coding_agent."
            )
        return job.to_dict()


class _NoArgs(BaseModel):
    pass


class ListCodingBackendsTool(Tool[_NoArgs, dict[str, Any]]):
    """List available coding CLI backends and their versions."""

    name = "list_coding_backends"
    description = "List available coding CLI backends (claude, opencode) and their status."
    args_schema = _NoArgs
    sensitivity = "safe"

    async def execute(self, args: _NoArgs, ctx: ToolContext) -> dict[str, Any]:
        results: dict[str, Any] = {}
        for name, backend in BACKENDS.items():
            ok, diag = await backend.check_available()
            results[name] = {"available": ok, "detail": diag}
        return results
