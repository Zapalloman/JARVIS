"""How to start a local MCP stdio server."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class McpServerConfig:
    name: str
    command: tuple[str, ...]
    cwd: Path | None = None
    timeout_seconds: float = 30.0
    # The only variables added to the SDK's safe defaults. May hold a secret, so
    # it stays out of repr() and therefore out of logs.
    env: Mapping[str, str] = field(default_factory=dict, repr=False)
