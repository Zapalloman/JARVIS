"""Docker-based sandboxed code runner.

Runs code snippets in ephemeral Docker containers with:
  - No network access (--network none)
  - Memory cap (256 MB)
  - CPU throttle (0.5 cores)
  - PID limit (64 — prevents fork bombs)
  - Stdin-only input; stdout+stderr captured and returned

Supported languages and their container images:
  python      → python:3.12-slim   (python reads from stdin)
  bash        → python:3.12-slim   (bash already in slim image)
  javascript  → node:20-alpine     (node reads script from stdin when not a tty)
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass

_MAX_OUTPUT = 4_000  # chars — truncate before returning to LLM

LANGUAGE_CONFIG: dict[str, tuple[str, list[str]]] = {
    "python": ("python:3.12-slim", ["python"]),
    "bash": ("python:3.12-slim", ["bash"]),
    "javascript": ("node:20-alpine", ["node"]),
}

_SECURITY_FLAGS = [
    "--rm",
    "--network",
    "none",
    "--memory",
    "256m",
    "--cpus",
    "0.5",
    "--pids-limit",
    "64",
    "-i",  # keep stdin open so we can pipe code
]


@dataclass
class RunResult:
    output: str
    exit_code: int
    timed_out: bool

    @property
    def success(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


class DockerCodeRunner:
    """Thin wrapper around `docker run` for sandboxed snippet execution."""

    def build_command(self, image: str, cmd: list[str]) -> list[str]:
        return ["docker", "run", *_SECURITY_FLAGS, image, *cmd]

    async def check_available(self) -> tuple[bool, str]:
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker",
                "version",
                "--format",
                "{{.Server.Version}}",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_b, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
            if proc.returncode == 0:
                version = stdout_b.decode(errors="replace").strip()
                return True, f"Docker {version}"
            return False, "Docker daemon not running"
        except FileNotFoundError:
            return False, "docker CLI no encontrado en PATH"
        except Exception as exc:
            return False, str(exc)

    async def run(self, language: str, code: str, *, run_timeout: int = 30) -> RunResult:
        image, cmd = LANGUAGE_CONFIG[language]
        docker_cmd = self.build_command(image, cmd)
        try:
            proc = await asyncio.create_subprocess_exec(
                *docker_cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            try:
                async with asyncio.timeout(run_timeout):
                    stdout_b, _ = await proc.communicate(input=code.encode())
                raw = stdout_b.decode(errors="replace")
                if len(raw) > _MAX_OUTPUT:
                    raw = raw[:_MAX_OUTPUT] + f"\n[output truncado - {len(raw)} chars totales]"
                return RunResult(output=raw, exit_code=proc.returncode or 0, timed_out=False)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                return RunResult(
                    output=f"[timeout: contenedor terminado despues de {run_timeout}s]",
                    exit_code=-1,
                    timed_out=True,
                )
        except Exception as exc:
            return RunResult(
                output=f"error al iniciar contenedor Docker: {exc}",
                exit_code=-1,
                timed_out=False,
            )
