"""The owner's reminders, persisted under ``data/`` (git-ignored, 0600)."""

from __future__ import annotations

import json
import os
import secrets
import threading
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path


@dataclass
class Reminder:
    id: str
    text: str
    due: str  # ISO 8601 with offset
    created: str
    fired: str = ""  # when it was delivered; empty while pending

    @property
    def due_at(self) -> datetime:
        return datetime.fromisoformat(self.due)


class ReminderStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> list[Reminder]:
        if not self.path.exists():
            return []
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return [Reminder(**row) for row in data.get("reminders", [])]

    def _save(self, reminders: list[Reminder]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"reminders": [asdict(r) for r in reminders]}, ensure_ascii=False, indent=2
        )
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload + "\n")
        os.replace(tmp, self.path)

    def add(self, text: str, due: datetime) -> Reminder:
        if due.tzinfo is None:
            raise ValueError("due must be timezone-aware")
        with self._lock:
            reminders = self.load()
            reminder = Reminder(
                id=secrets.token_hex(4),
                text=text,
                due=due.isoformat(timespec="minutes"),
                created=datetime.now(UTC).isoformat(timespec="seconds"),
            )
            reminders.append(reminder)
            self._save(reminders)
            return reminder

    def pending(self) -> list[Reminder]:
        return sorted((r for r in self.load() if not r.fired), key=lambda r: r.due_at)

    def due(self, now: datetime) -> list[Reminder]:
        return [r for r in self.pending() if r.due_at <= now]

    def mark_fired(self, reminder_id: str, when: datetime) -> None:
        with self._lock:
            reminders = self.load()
            for r in reminders:
                if r.id == reminder_id:
                    r.fired = when.isoformat(timespec="seconds")
            # Keep only the last 50 delivered ones; pending ones always stay.
            fired = sorted((r for r in reminders if r.fired), key=lambda r: r.fired)[-50:]
            keep = {r.id for r in fired}
            self._save([r for r in reminders if not r.fired or r.id in keep])

    def cancel(self, reminder_id: str) -> bool:
        with self._lock:
            reminders = self.load()
            kept = [r for r in reminders if r.id != reminder_id or r.fired]
            if len(kept) == len(reminders):
                return False
            self._save(kept)
            return True
