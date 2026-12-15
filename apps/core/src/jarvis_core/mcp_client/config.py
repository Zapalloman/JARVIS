"""Configuration loader for local MCP stdio servers."""

from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class McpServerConfig:
    name: str
    command: tuple[str, ...]
    cwd: Path | None = None
    timeout_seconds: float = 30.0


def _skip(name: str, reason: str) -> None:
    logger.warning("Skipping MCP server %r: %s", name, reason)


def _parse_entry(name: str, raw: Any) -> McpServerConfig | None:
    if not isinstance(raw, dict):
        _skip(name, "invalid entry")
        return None
    if "env" in raw:
        _skip(name, "env is not supported")
        return None

    command_raw = raw.get("command")
    if not isinstance(command_raw, list) or not command_raw:
        _skip(name, "invalid command")
        return None
    command: list[str] = []
    for part in command_raw:
        if not isinstance(part, str) or not part:
            _skip(name, "invalid command")
            return None
        command.append(part)
    command[0] = os.path.expanduser(command[0])

    cwd_raw = raw.get("cwd")
    if cwd_raw is None:
        cwd: Path | None = None
    elif isinstance(cwd_raw, str) and cwd_raw:
        cwd = Path(os.path.expanduser(cwd_raw))
    else:
        _skip(name, "invalid cwd")
        return None

    timeout_raw = raw.get("timeout_seconds", 30.0)
    if isinstance(timeout_raw, bool) or not isinstance(timeout_raw, (int, float)):
        _skip(name, "invalid timeout")
        return None
    timeout = float(timeout_raw)
    if not math.isfinite(timeout) or timeout <= 0:
        _skip(name, "invalid timeout")
        return None

    return McpServerConfig(
        name=name,
        command=tuple(command),
        cwd=cwd,
        timeout_seconds=timeout,
    )


def load_mcp_servers(path: Path) -> dict[str, McpServerConfig]:
    """Load MCP server definitions, ignoring invalid entries without raising."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError):
        logger.warning("Could not read MCP servers configuration")
        return {}

    try:
        data = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        logger.warning("Invalid MCP servers configuration")
        return {}

    if not isinstance(data, dict):
        logger.warning("Invalid MCP servers configuration")
        return {}
    servers_raw = data.get("servers")
    if not isinstance(servers_raw, dict):
        logger.warning("Invalid MCP servers configuration")
        return {}

    servers: dict[str, McpServerConfig] = {}
    for raw_name, entry in servers_raw.items():
        if not isinstance(raw_name, str) or not raw_name:
            continue
        config = _parse_entry(raw_name, entry)
        if config is not None:
            servers[config.name] = config
    return servers
