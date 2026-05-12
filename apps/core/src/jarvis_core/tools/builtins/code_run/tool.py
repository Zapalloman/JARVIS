"""CodeRunTool — execute code snippets in an isolated Docker container.

Use this for small self-contained code snippets: calculations, data transforms,
quick prototypes.  The container has no network access and no access to the host
filesystem.

For multi-file projects or long-running coding tasks use ``coding_agent`` instead.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.code_run.runner import DockerCodeRunner

_runner = DockerCodeRunner()
_DEFAULT_TIMEOUT = 30
_MAX_TIMEOUT = 60


class CodeRunArgs(BaseModel):
    code: str = Field(description="Source code to execute.")
    language: Literal["python", "bash", "javascript"] = Field(
        description="Programming language: python, bash, or javascript."
    )
    timeout: int = Field(
        default=_DEFAULT_TIMEOUT,
        ge=1,
        le=_MAX_TIMEOUT,
        description=f"Execution timeout in seconds (1-{_MAX_TIMEOUT}). Default {_DEFAULT_TIMEOUT}.",
    )


class CodeRunTool(Tool[CodeRunArgs, dict[str, Any]]):
    """Run a code snippet in a Docker sandbox with no network or filesystem access.

    Use this for:
    - Quick calculations or data processing.
    - Testing a small script or function.
    - Verifying generated code before showing it to the user.

    Constraints:
    - No network, no host filesystem, 256 MB RAM, 0.5 CPU, max 60s.
    - stdout + stderr are merged and returned (max 4 000 chars).

    For larger projects (multiple files, dependencies, long execution) use
    ``coding_agent`` instead.
    """

    name = "code_run"
    description = (
        "Execute a short code snippet (Python, Bash, or JavaScript) in an isolated "
        "Docker container with no network access.  Returns combined stdout/stderr and "
        "exit code.  Timeout max 60s.  For multi-file projects use coding_agent."
    )
    args_schema = CodeRunArgs
    sensitivity = "confirm"

    async def execute(self, args: CodeRunArgs, ctx: ToolContext) -> dict[str, Any]:
        available, diag = await _runner.check_available()
        if not available:
            raise ToolError(
                f"Docker no disponible: {diag}.  "
                "Verifica que Docker esté instalado y el daemon esté corriendo "
                "(sudo systemctl start docker)."
            )

        result = await _runner.run(args.language, args.code, run_timeout=args.timeout)

        return {
            "language": args.language,
            "exit_code": result.exit_code,
            "timed_out": result.timed_out,
            "success": result.success,
            "output": result.output,
        }
