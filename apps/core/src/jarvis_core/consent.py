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


def is_personal_cloud_consented(path: Path) -> bool:
    """True if the owner has granted cloud routing for personal-sensitive data."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(data.get(_PERSONAL_CLOUD_KEY))


def grant_personal_cloud_consent(path: Path) -> None:
    """Persist the owner's one-time grant. Idempotent; merges into existing state."""
    data: dict[str, object] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
    data[_PERSONAL_CLOUD_KEY] = True
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
