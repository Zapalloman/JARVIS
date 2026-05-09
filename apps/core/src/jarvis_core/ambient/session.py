"""AmbientSession — rolling transcript window with token budget.

The session accumulates TranscriptSegments from a live diarization stream,
keeps the window within a token budget by dropping the oldest entries, and
exposes three async operations against an LLMProvider:

    summarize_window()  — 3-5 bullet summary of recent discussion.
    answer_now(q)       — answer a specific question about the window.
    followups()         — suggest action items from the window.

Privacy rules (ADR 0004 + 0011):
- The window lives in memory only; no automatic persistence.
- Callers are responsible for encrypting segments to disk if they opt-in
  (see `policy_hook.apply_ambient_policy` which forces local providers).
- No segment text is logged at DEBUG level or above.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field

from jarvis_core.llm.base import ChatMessage, LLMProvider

# Rough chars-per-token estimate (GPT-4 / Claude are ~4 chars/token).
_CHARS_PER_TOKEN: int = 4


@dataclass
class TranscriptSegment:
    """One diarized speech segment from the ambient stream."""

    speaker_id: str
    text: str
    t_start: float
    t_end: float
    is_owner: bool = False

    def estimated_tokens(self) -> int:
        return max(1, len(self.text) // _CHARS_PER_TOKEN)


class AmbientSession:
    """Rolling transcript window + LLM operations over it.

    Args:
        provider:   LLM provider used for summarize/answer/followups calls.
        owner_label: Display label for the enrolled owner in the transcript.
        max_tokens: Rolling window budget. Oldest segments are dropped first.
        session_id: Optional identifier (for future memory integration).
    """

    def __init__(
        self,
        *,
        provider: LLMProvider,
        owner_label: str = "Tú",
        max_tokens: int = 4_000,
        session_id: str | None = None,
    ) -> None:
        self._provider = provider
        self._owner_label = owner_label
        self._max_tokens = max_tokens
        self._session_id = session_id
        self._segments: deque[TranscriptSegment] = deque()
        self._token_count: int = 0
        self._active: bool = True

    # ── public API ─────────────────────────────────────────────────────────────

    def add_segment(self, segment: TranscriptSegment) -> None:
        """Append a new segment and trim the window to budget."""
        self._segments.append(segment)
        self._token_count += segment.estimated_tokens()
        self._trim_to_budget()

    @property
    def is_active(self) -> bool:
        return self._active

    @property
    def segment_count(self) -> int:
        return len(self._segments)

    @property
    def estimated_tokens(self) -> int:
        return self._token_count

    def close(self) -> None:
        """Stop the session and release the in-memory transcript."""
        self._active = False
        self._segments.clear()
        self._token_count = 0

    async def answer_now(self, question: str) -> str:
        """Answer a specific question about the current transcript window."""
        if not self._segments:
            return "(sin transcripción disponible)"
        context = self._build_context()
        messages = [
            ChatMessage(
                role="user",
                content=(
                    "Estás analizando la transcripción de una sesión en curso.\n\n"
                    f"<transcripcion>\n{context}\n</transcripcion>\n\n"
                    f"Responde de forma concisa: {question}"
                ),
            )
        ]
        response = await self._provider.chat(messages)
        return response.content

    async def summarize_window(self) -> str:
        """Return a 3-5 bullet summary of the current window."""
        if not self._segments:
            return "(sin transcripción disponible)"
        context = self._build_context()
        messages = [
            ChatMessage(
                role="user",
                content=(
                    "Resume en 3-5 puntos clave la siguiente transcripción "
                    "(sé conciso, usa viñetas):\n\n"
                    f"<transcripcion>\n{context}\n</transcripcion>"
                ),
            )
        ]
        response = await self._provider.chat(messages)
        return response.content

    async def followups(self) -> list[str]:
        """Suggest up to 5 follow-up action items from the window."""
        if not self._segments:
            return []
        context = self._build_context()
        messages = [
            ChatMessage(
                role="user",
                content=(
                    "Basándote en esta transcripción, sugiere hasta 5 acciones "
                    "de seguimiento. Responde con una lista numerada, una por línea:\n\n"
                    f"<transcripcion>\n{context}\n</transcripcion>"
                ),
            )
        ]
        response = await self._provider.chat(messages)
        items = _parse_numbered_list(response.content)
        return items[:5]

    # ── internals ──────────────────────────────────────────────────────────────

    def _trim_to_budget(self) -> None:
        # Always keep at least the most recent segment even if it alone exceeds budget.
        while self._token_count > self._max_tokens and len(self._segments) > 1:
            dropped = self._segments.popleft()
            self._token_count -= dropped.estimated_tokens()
        self._token_count = max(0, self._token_count)

    def _build_context(self) -> str:
        lines: list[str] = []
        for seg in self._segments:
            ts = _fmt_time(seg.t_start)
            label = self._owner_label if seg.is_owner else seg.speaker_id
            lines.append(f"[{ts}] {label}: {seg.text}")
        return "\n".join(lines)


# ── helpers ────────────────────────────────────────────────────────────────────


def _fmt_time(seconds: float) -> str:
    """Format fractional seconds as MM:SS."""
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}:{s:02d}"


_NUMBERED_RE = re.compile(r"^\s*\d+[.)]\s+")


def _parse_numbered_list(text: str) -> list[str]:
    """Extract items from a numbered list in LLM output."""
    return [
        _NUMBERED_RE.sub("", line).strip()
        for line in text.splitlines()
        if _NUMBERED_RE.match(line)
    ]
