"""ShellRunTool — execute a shell command inside the configured workspace.

Security contract:
- cwd is always set to `workspace`; the process cannot cd outside it via
  the subprocess call itself (though a command like `cd /etc && cat passwd`
  still works at the shell level — full containment requires Phase 3c Docker).
- A hard blocklist rejects obviously destructive patterns even if consent was
  granted.
- sensitivity = "confirm": the dispatcher asks the user before every call.
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError

# Always-blocked command patterns — rejected before any subprocess is spawned.
# These are the most obviously destructive / irreversible actions. The list is
# intentionally short; anything not listed still requires user confirmation.
_BLOCKED_RE = re.compile(
    r"""
    (?:^|\s|\|)(?:
        sudo                        |   # privilege escalation
        rm\s+(?:-[a-z]*r[a-z]*\s+)?/   |   # rm ... /  (root or near-root delete)
        mkfs                        |   # format a filesystem
        dd\s+(?:if|of)=/dev/        |   # raw disk write/read
        :\s*\(\s*\)\s*\{.*fork      |   # fork bomb
        \bshred\b                       # irrecoverable file wipe
    )
    """,
    re.VERBOSE | re.IGNORECASE,
)


class ShellRunArgs(BaseModel):
    command: str = Field(description="Shell command to execute inside the workspace.")
    timeout: int = Field(default=30, ge=1, le=300, description="Timeout in seconds (1-300).")


class ShellRunTool(Tool[ShellRunArgs, dict[str, Any]]):
    """Run an arbitrary shell command sandboxed to the workspace directory.

    The workspace is created on first use if it does not exist. The process
    inherits a clean environment (no extra env vars injected); stdout + stderr
    are captured and returned as strings.
    """

    name = "shell_run"
    description = (
        "Execute a shell command inside the configured workspace directory. "
        "Use for file listing, text processing, running scripts, etc."
    )
    args_schema = ShellRunArgs
    sensitivity = "confirm"

    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace

    async def execute(self, args: ShellRunArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        if _BLOCKED_RE.search(args.command):
            raise ToolError(f"Command blocked by safety policy: {args.command!r}")

        self._workspace.mkdir(parents=True, exist_ok=True)

        proc = await asyncio.create_subprocess_shell(
            args.command,
            cwd=self._workspace,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=args.timeout
            )
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            raise ToolError(f"Command timed out after {args.timeout}s: {args.command!r}") from None

        return {
            "stdout": stdout_b.decode(errors="replace"),
            "stderr": stderr_b.decode(errors="replace"),
            "returncode": proc.returncode,
            "cwd": str(self._workspace),
        }
