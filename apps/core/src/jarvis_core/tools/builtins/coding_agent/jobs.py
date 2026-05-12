"""Background coding-agent job store.

Module-level singleton dict `_JOBS` holds every `CodingJob` for the lifetime
of the process.  Each job has a unique ID and tracks the subprocess lifecycle
(running → done/error).

The actual subprocess is run as an asyncio Task so the calling code returns
immediately and the user can keep chatting while the agent works.
"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

# ── Job store ────────────────────────────────────────────────────────────

_JOBS: dict[str, CodingJob] = {}


def new_job_id() -> str:
    return secrets.token_hex(6)


def get_job(job_id: str) -> CodingJob | None:
    return _JOBS.get(job_id)


def register_job(job: CodingJob) -> None:
    _JOBS[job.job_id] = job


def list_jobs() -> list[CodingJob]:
    return list(_JOBS.values())


# ── CodingJob ────────────────────────────────────────────────────────────


@dataclass
class CodingJob:
    """Tracks one background coding-agent subprocess."""

    job_id: str
    task: str
    cli: str
    model: str | None
    working_dir: str
    status: Literal["running", "done", "error"] = "running"
    output: str = ""
    returncode: int | None = None
    started_at: datetime = field(default_factory=datetime.now)
    ended_at: datetime | None = None
    _bg_task: asyncio.Task[None] | None = field(default=None, repr=False, compare=False)

    @property
    def elapsed_seconds(self) -> float | None:
        if self.ended_at:
            return (self.ended_at - self.started_at).total_seconds()
        return (datetime.now() - self.started_at).total_seconds()

    def to_dict(self) -> dict[str, object]:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "cli": self.cli,
            "model": self.model or "default",
            "working_dir": self.working_dir,
            "elapsed_s": round(self.elapsed_seconds or 0, 1),
            "returncode": self.returncode,
            "output": self.output[-3000:] if len(self.output) > 3000 else self.output,
        }

    def attach_task(self, task: asyncio.Task[None]) -> None:
        self._bg_task = task

    def cancel(self) -> None:
        if self._bg_task and not self._bg_task.done():
            self._bg_task.cancel()
