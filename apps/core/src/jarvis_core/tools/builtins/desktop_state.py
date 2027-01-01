"""Shared state and privacy rules for desktop observation and actions.

- `ObservationStore`: the last window each conversation observed, with its
  elements, so an action can name "element 12" and the confirmation can say
  what element 12 is. Actions re-read the window before acting anyway.
- `ActionGuard`: per-conversation step budget and halt flag ("Jarvis, para",
  or a denied confirmation stops the rest of the turn).
- Privacy rules that hold in every autonomy mode: password fields, files and
  folders that hold secrets, and text that looks like a key are off limits.
"""

from __future__ import annotations

import re
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from jarvis_core.redact.secrets import mask_secrets

DEFAULT_MAX_STEPS = 30


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold().strip()


@dataclass(frozen=True)
class Element:
    index: int
    role: str
    subrole: str = ""
    label: str = ""
    automation_id: str = ""
    actions: tuple[str, ...] = ()
    enabled: bool = True

    @property
    def name(self) -> str:
        """Short human name for confirmations."""
        text = " ".join(self.label.split())
        if len(text) > 60:
            text = text[:57] + "…"
        return text or self.subrole or self.role

    def same_as(self, other: Element) -> bool:
        return (
            self.role == other.role
            and self.subrole == other.subrole
            and self.label == other.label
            and self.automation_id == other.automation_id
        )


def parse_elements(rows: Any) -> list[Element]:
    elements: list[Element] = []
    if not isinstance(rows, list):
        return elements
    for row in rows:
        if not isinstance(row, dict):
            continue
        index = row.get("element_index")
        role = row.get("role")
        if not isinstance(index, int) or not isinstance(role, str):
            continue
        label = row.get("label") or row.get("title") or row.get("description") or ""
        actions = row.get("actions") or []
        elements.append(
            Element(
                index=index,
                role=role,
                subrole=str(row.get("subrole") or ""),
                label=str(label),
                automation_id=str(row.get("automation_id") or ""),
                actions=tuple(str(a) for a in actions if isinstance(a, str)),
                enabled=row.get("enabled", True) is not False,
            )
        )
    return elements


@dataclass
class Observation:
    app: str
    bundle_id: str
    pid: int
    window_id: int
    window_title: str
    elements: dict[int, Element] = field(default_factory=dict)
    at: float = field(default_factory=time.monotonic)


class ObservationStore:
    def __init__(self) -> None:
        self._last: dict[str, Observation] = {}

    def put(self, session_id: str | None, observation: Observation) -> None:
        self._last[session_id or ""] = observation

    def get(self, session_id: str | None) -> Observation | None:
        return self._last.get(session_id or "")

    def clear(self) -> None:
        self._last.clear()


class ActionGuard:
    """Step budget per owner turn and a halt switch."""

    def __init__(self, max_steps: int = DEFAULT_MAX_STEPS) -> None:
        self.max_steps = max_steps
        self._steps: dict[str, int] = {}
        self._halted: set[str] = set()

    def on_owner_turn(self, session_id: str | None, text: str) -> bool:
        """Call at the start of each owner turn. True when it is a stop command."""
        key = session_id or ""
        self._steps[key] = 0
        if is_stop_command(text):
            self._halted.add(key)
            return True
        self._halted.discard(key)
        return False

    def halted_reason(self, session_id: str | None) -> str | None:
        if (session_id or "") in self._halted:
            return "Detenido: no hago más acciones en el escritorio hasta su próxima orden."
        return None

    def halt(self, session_id: str | None) -> None:
        self._halted.add(session_id or "")

    def check_and_count(self, session_id: str | None) -> str | None:
        """None when the action may run (and counts it), else why not."""
        key = session_id or ""
        if key in self._halted:
            return "Detenido: no hago más acciones en el escritorio hasta su próxima orden."
        steps = self._steps.get(key, 0)
        if steps >= self.max_steps:
            return (
                f"Llegué al límite de {self.max_steps} acciones en esta tarea. "
                "Pídame que siga si quiere continuar."
            )
        self._steps[key] = steps + 1
        return None

    def reset(self) -> None:
        self._steps.clear()
        self._halted.clear()


_STOP = re.compile(
    r"^\W*(?:jarvis\W+)?(?:para|parale|detente|detenete|alto|stop|basta|cancela(?:lo)?)\W*"
    r"(?:ya|ahora|todo|jarvis)?\W*$"
)


def is_stop_command(text: str) -> bool:
    return _STOP.match(fold(text)) is not None


# ── Privacy rules (every autonomy mode) ──────────────────────────────────

_SECURE_ROLES = {"axsecuretextfield"}

_SENSITIVE_PATH = re.compile(
    r"(?:^|[\s/\"'(])\.env(?:\.[\w-]+)?\b"
    r"|(?:^|[\s/\"'(])\.ssh\b"
    r"|(?:^|[\s/\"'(~])secrets(?:/|\b)"
    r"|\bid_(?:rsa|ed25519|ecdsa|dsa)\b"
    r"|\.(?:pem|p12|pfx|keychain(?:-db)?)\b"
    r"|(?:^|[\s/\"'(])\.(?:aws|gnupg|netrc|npmrc|pypirc)\b",
    re.IGNORECASE,
)


def is_secure_field(element: Element) -> bool:
    return element.role.lower() in _SECURE_ROLES or element.subrole.lower() in _SECURE_ROLES


def touches_secret_files(text: str) -> bool:
    """A window title or path that names a secrets file or folder."""
    return _SENSITIVE_PATH.search(text) is not None


def looks_like_secret(text: str, known_values: list[str] | None = None) -> bool:
    """Text that would be masked as a key/token if it were read back."""
    _, count = mask_secrets(text, known_values or [])
    return count > 0


# Module-level singletons shared by desktop_observe and the action tools.
OBSERVATIONS = ObservationStore()
GUARD = ActionGuard()
