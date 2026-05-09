"""Ambient trigger detection — name mention, hotkey, explicit API call.

ANTI-INJECTION CONTRACT (ADR 0011):
    Transcript text from non-owner speakers is NEVER executed as an instruction.
    `process_segment` returns None for any segment where `is_owner=False`,
    regardless of what the text says.

    Only the enrolled owner can trigger an action, via:
      1. Name-mention in their own speech  (is_owner=True + pattern match)
      2. Hotkey  (is_owner=True + hotkey_active=True)
      3. Direct API call  (trigger_now)

This is the single enforcement point for the anti-injection rule in ambient mode.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class AmbientTriggerEvent:
    """Emitted when the owner triggers Jarvis in ambient mode."""

    kind: Literal["name_mention", "hotkey", "api"]
    text: str
    t_start: float = 0.0


class AmbientTriggers:
    """Decides whether an incoming transcript segment should trigger Jarvis.

    Args:
        owner_name:  The wake name to look for in owner speech (case-insensitive).
                     Matched as a whole word; trailing punctuation is tolerated.
    """

    def __init__(self, *, owner_name: str = "Jarvis") -> None:
        self._pattern = re.compile(
            rf"(?i)\b{re.escape(owner_name)}\b",
        )

    def process_segment(
        self,
        text: str,
        *,
        is_owner: bool,
        hotkey_active: bool = False,
        t_start: float = 0.0,
    ) -> AmbientTriggerEvent | None:
        """Evaluate one transcript segment.

        Returns an `AmbientTriggerEvent` if Jarvis should act, else None.

        Args:
            text:          The transcribed text of this segment.
            is_owner:      True only if speaker verification confirmed this is
                           the enrolled owner.  **Must be False for any other
                           voice.**  This is the anti-injection gate.
            hotkey_active: True if the PTT/hotkey is held while this segment
                           arrived (e.g. the user pressed a side button).
            t_start:       Segment start timestamp in seconds.
        """
        # ── ANTI-INJECTION GATE ──────────────────────────────────────────────
        # Non-owner speech is transcribed and stored in the window, but it can
        # never be an instruction to Jarvis. Return immediately.
        if not is_owner:
            return None

        # ── hotkey takes precedence over name matching ────────────────────────
        if hotkey_active:
            return AmbientTriggerEvent(kind="hotkey", text=text, t_start=t_start)

        # ── name-mention in owner speech ──────────────────────────────────────
        if self._pattern.search(text):
            return AmbientTriggerEvent(kind="name_mention", text=text, t_start=t_start)

        return None

    def trigger_now(self, question: str = "") -> AmbientTriggerEvent:
        """Programmatic trigger (e.g. from a UI button or another tool).

        Always returns an event regardless of speaker state.
        Caller is responsible for ensuring this is from a trusted source.
        """
        return AmbientTriggerEvent(kind="api", text=question)
