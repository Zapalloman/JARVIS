"""CLI backend runners for the coding agent.

Each backend knows how to build the command line for its CLI tool and run
it as an asyncio subprocess.  Output (stdout + stderr merged) is streamed
into the provided ``CodingJob`` as it arrives so status checks reflect
partial progress.

Backend contracts:
  - ``build_command(task, model, working_dir)`` → ``list[str]``
  - ``run(job)`` → captures output; sets job.status / job.returncode / job.ended_at

Adding a new backend: subclass ``CodingBackend``, implement both methods,
register in ``BACKENDS``.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path

from jarvis_core.tools.builtins.coding_agent.jobs import CodingJob

_DEFAULT_TIMEOUT = 600  # 10 minutes — coding projects take time


class CodingBackend(ABC):
    """Abstract base for a CLI coding backend."""

    name: str

    @abstractmethod
    def build_command(self, task: str, model: str | None, working_dir: str) -> list[str]:
        """Return the argv list to pass to asyncio.create_subprocess_exec."""

    @abstractmethod
    async def check_available(self) -> tuple[bool, str]:
        """Return (is_available, diagnostic_message)."""

    async def run(self, job: CodingJob, run_timeout: int = _DEFAULT_TIMEOUT) -> None:
        """Execute the job subprocess.  Updates job in-place.  Never raises."""
        import contextlib

        cmd = self.build_command(job.task, job.model, job.working_dir)
        working_path = Path(job.working_dir).expanduser()
        working_path.mkdir(parents=True, exist_ok=True)

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=working_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            try:
                async with asyncio.timeout(run_timeout):
                    stdout_b, _ = await proc.communicate()
                job.output = stdout_b.decode(errors="replace")
                job.returncode = proc.returncode
                job.status = "done" if proc.returncode == 0 else "error"
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                job.output += f"\n[timeout: proceso terminado después de {run_timeout}s]"
                job.status = "error"
                job.returncode = -1
        except Exception as exc:
            job.output = f"error al iniciar el proceso: {exc}"
            job.status = "error"
            job.returncode = -1
        finally:
            job.ended_at = datetime.now()


class ClaudeCodeBackend(CodingBackend):
    """Uses the ``claude`` CLI in non-interactive print mode (-p)."""

    name = "claude"

    # Default cheap model for agent tasks unless caller overrides.
    DEFAULT_MODEL = "claude-haiku-4-5-20251001"

    def build_command(self, task: str, model: str | None, working_dir: str) -> list[str]:
        chosen = model or self.DEFAULT_MODEL
        return [
            "claude",
            "--model",
            chosen,
            "--dangerously-skip-permissions",
            "-p",
            task,
        ]

    async def check_available(self) -> tuple[bool, str]:
        try:
            proc = await asyncio.create_subprocess_exec(
                "claude",
                "--version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_b, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
            version = stdout_b.decode(errors="replace").strip().split("\n")[0]
            return True, version
        except FileNotFoundError:
            return False, "claude CLI no encontrado en PATH"
        except Exception as exc:
            return False, str(exc)


class OpenCodeBackend(CodingBackend):
    """Uses the ``opencode`` CLI in run mode."""

    name = "opencode"

    def build_command(self, task: str, model: str | None, working_dir: str) -> list[str]:
        cmd = ["opencode", "run", task]
        if model:
            cmd = ["opencode", "run", "--model", model, task]
        return cmd

    async def check_available(self) -> tuple[bool, str]:
        try:
            proc = await asyncio.create_subprocess_exec(
                "opencode",
                "--version",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_b, _ = await asyncio.wait_for(proc.communicate(), timeout=5)
            version = stdout_b.decode(errors="replace").strip().split("\n")[0]
            return True, version
        except FileNotFoundError:
            return False, "opencode CLI no encontrado en PATH"
        except Exception as exc:
            return False, str(exc)


# ── Registry ──────────────────────────────────────────────────────────────

BACKENDS: dict[str, CodingBackend] = {
    "claude": ClaudeCodeBackend(),
    "opencode": OpenCodeBackend(),
}


def get_backend(name: str) -> CodingBackend:
    if name not in BACKENDS:
        raise KeyError(f"CLI de código desconocido: {name!r}. Opciones: {list(BACKENDS)}")
    return BACKENDS[name]
