"""The owner's list of connections, persisted under ``data/`` (git-ignored, 0600).

The list is per install and changes over time: services are added from the
catalog or as a custom URL, several accounts of the same service get their
own label, and each entry remembers the last observed session status.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from jarvis_core.connections.catalog import get_template

Status = Literal["never", "signed_in", "signed_out", "unknown"]


@dataclass
class Connection:
    id: str
    service: str
    label: str
    base_url: str = ""
    status: Status = "never"
    checked_at: str = ""

    @property
    def template_urls(self) -> tuple[str, str]:
        return get_template(self.service).urls(self.base_url)


def _slug(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.lower())
    ascii_text = "".join(c for c in folded if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-") or "servicio"


class ConnectionStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> list[Connection]:
        if not self.path.exists():
            return []
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return [Connection(**row) for row in data.get("connections", [])]

    def save(self, connections: list[Connection]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"connections": [asdict(c) for c in connections]}, ensure_ascii=False, indent=2
        )
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
        os.replace(tmp, self.path)

    def add(self, service: str, label: str = "", base_url: str = "") -> Connection:
        template = get_template(service)
        if template.needs_base_url and not base_url:
            raise ValueError(f"{template.name} necesita la dirección (URL) de tu sitio")
        if base_url and not re.match(r"https?://", base_url):
            base_url = "https://" + base_url
        connections = self.load()
        label = label.strip() or template.name
        new_id, n = _slug(label), 2
        taken = {c.id for c in connections}
        while new_id in taken:
            new_id, n = f"{_slug(label)}-{n}", n + 1
        connection = Connection(new_id, service, label, base_url.rstrip("/"))
        connections.append(connection)
        self.save(connections)
        return connection

    def remove(self, connection_id: str) -> bool:
        connections = self.load()
        kept = [c for c in connections if c.id != connection_id]
        if len(kept) == len(connections):
            return False
        self.save(kept)
        return True

    def update_status(self, connection_id: str, status: Status) -> None:
        connections = self.load()
        for c in connections:
            if c.id == connection_id:
                c.status = status
                c.checked_at = datetime.now(UTC).isoformat(timespec="seconds")
        self.save(connections)
