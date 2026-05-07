"""Redactor: replace PII with stable placeholders and reverse after LLM response.

Usage pattern (one round-trip):

    redactor = Redactor()
    redacted_messages, reverse_map = redactor.redact_messages(messages)
    response = await provider.chat(redacted_messages, ...)
    clean_response = redactor.reverse_response(response, reverse_map)

The reverse map is per-call and ephemeral — it is returned from `redact` so
the caller controls its lifetime. The `Redactor` itself is stateless between
calls (counters reset each call), making it safe to share across requests.

Placeholder format: `[KIND_N]` where KIND is the entity type and N is a
monotonically increasing integer per kind per call. Example:
  Juan Pérez  → [PERSON_1]
  María López → [PERSON_2]
  foo@bar.com → [EMAIL_1]
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from jarvis_core.redact.detector import PiiSpan, detect

if TYPE_CHECKING:
    from jarvis_core.llm.base import ChatMessage, ChatResponse

ReverseMap = dict[str, str]


@dataclass
class Redactor:
    """Stateless PII replacer. One instance can be shared across requests."""

    lang: str = "es"

    def redact(self, text: str) -> tuple[str, ReverseMap]:
        """Replace PII in `text` with typed placeholders.

        Returns the redacted text and a reverse map (placeholder → original).
        The same original value always gets the same placeholder within one call.
        """
        spans = detect(text, lang=self.lang)
        if not spans:
            return text, {}

        # Build forward map (original → placeholder) and reverse map.
        counters: dict[str, int] = defaultdict(int)
        forward: dict[str, str] = {}  # original_text → placeholder
        reverse: ReverseMap = {}  # placeholder → original_text

        def _placeholder(span: PiiSpan) -> str:
            key = span.text
            if key not in forward:
                counters[span.kind] += 1
                ph = f"[{span.kind}_{counters[span.kind]}]"
                forward[key] = ph
                reverse[ph] = key
            return forward[key]

        # Replace spans right-to-left so indices stay valid.
        result = list(text)
        for span in sorted(spans, key=lambda s: s.start, reverse=True):
            ph = _placeholder(span)
            result[span.start : span.end] = list(ph)

        return "".join(result), reverse

    def reverse(self, text: str, reverse_map: ReverseMap) -> str:
        """Restore placeholders to their original values."""
        if not reverse_map:
            return text
        result = text
        for placeholder, original in reverse_map.items():
            result = result.replace(placeholder, original)
        return result

    def redact_messages(
        self,
        messages: list[ChatMessage],
    ) -> tuple[list[ChatMessage], ReverseMap]:
        """Redact PII from all messages, returning new message list + combined reverse map.

        All messages share one reverse map so placeholders are stable across
        the full prompt (context turns + new user turn).
        """
        from jarvis_core.llm.base import ChatMessage as ChatMsg

        combined_reverse: ReverseMap = {}
        redacted: list[ChatMessage] = []

        for msg in messages:
            redacted_content, rev = self.redact(msg.content)
            # Merge: later occurrences of the same placeholder should not
            # overwrite an earlier one (they map to the same original anyway).
            for ph, orig in rev.items():
                combined_reverse.setdefault(ph, orig)
            redacted.append(ChatMsg(role=msg.role, content=redacted_content))

        return redacted, combined_reverse

    def reverse_response(
        self,
        response: ChatResponse,
        reverse_map: ReverseMap,
    ) -> ChatResponse:
        """Return a new ChatResponse with placeholders reversed in `content`."""
        if not reverse_map:
            return response
        clean = self.reverse(response.content, reverse_map)
        # dataclass replace to keep all other fields intact.
        return replace(response, content=clean)
