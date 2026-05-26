"""Persisted user consent for routing personal-sensitive data to the cloud.

Per ADR 0004, cloud egress of personal data requires the owner's consent. To
keep Jarvis autonomous (the user's explicit preference), consent is asked once
interactively and then *remembered on disk* — subsequent turns and restarts
route without re-prompting. The grant lives under ``data/`` (gitignored), never
in the repo.

The state file is a small JSON map so future consent flavours (e.g. per
third-party) can be added without a schema migration.
"""

from __future__ import annotations

import json
from pathlib import Path

_PERSONAL_CLOUD_KEY = "personal_cloud"
_TOOLS_KEY = "tools"


def _load(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(path: Path, data: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def is_personal_cloud_consented(path: Path) -> bool:
    """True if the owner has granted cloud routing for personal-sensitive data."""
    return bool(_load(path).get(_PERSONAL_CLOUD_KEY))


def grant_personal_cloud_consent(path: Path) -> None:
    """Persist the owner's one-time grant. Idempotent; merges into existing state."""
    data = _load(path)
    data[_PERSONAL_CLOUD_KEY] = True
    _save(path, data)


def is_tool_consented(path: Path, tool_name: str) -> bool:
    """True if the owner has already granted standing consent for ``tool_name``.

    Lets a sensitive tool (gmail_send, calendar_create_event, …) be confirmed
    once and then run without re-prompting (the owner's autonomy preference),
    while still keeping one explicit human authorization on record (rule 2).
    """
    tools = _load(path).get(_TOOLS_KEY)
    return isinstance(tools, list) and tool_name in tools


def grant_tool_consent(path: Path, tool_name: str) -> None:
    """Remember that the owner authorized ``tool_name``. Idempotent."""
    data = _load(path)
    tools = data.get(_TOOLS_KEY)
    if not isinstance(tools, list):
        tools = []
    if tool_name not in tools:
        tools.append(tool_name)
    data[_TOOLS_KEY] = tools
    _save(path, data)
