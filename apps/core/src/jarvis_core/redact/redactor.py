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

import json
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from jarvis_core.redact.detector import PiiSpan, detect

if TYPE_CHECKING:
    from jarvis_core.llm.base import ChatMessage, ChatResponse

ReverseMap = dict[str, str]

# Shape of the placeholders `redact` emits: `[KIND_N]`.
_PLACEHOLDER_KEY = re.compile(r"\[([A-Z]+)_(\d+)\]")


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
        pattern = re.compile("|".join(re.escape(key) for key in reverse_map))
        return pattern.sub(lambda match: reverse_map[match.group()], text)

    def _reverse_tolerant(self, text: str, reverse_map: ReverseMap) -> str:
        """Restore placeholders in tool-call arguments, tolerating LLM garbling.

        Besides the exact `[KIND_N]`, accept the forms LLMs write back:
        `KIND_N` (brackets lost), `KIND:KIND_N` and `[KIND:KIND_N]`. Bare forms
        need non-word boundaries on both sides, so `URL_12` or `MY_URL_1` never
        match a map that only holds `[URL_1]`. One regex pass: restored values
        are never re-scanned.
        """
        if not reverse_map:
            return text
        # Literal text a match can have → reverse_map key. Insertion order is the
        # alternation order: bracketed forms first, so a bare token never matches
        # inside a bracketed one.
        forms: dict[str, str] = {}
        for key in reverse_map:
            forms[key] = key
            match = _PLACEHOLDER_KEY.fullmatch(key)
            if match is not None:
                kind, number = match.groups()
                token = f"{kind}_{number}"
                forms[f"[{kind}:{token}]"] = key
                forms[f"{kind}:{token}"] = key
                forms[token] = key
        # Only bare forms need the boundary guard; brackets are self-delimiting.
        pattern = re.compile(
            "|".join(
                re.escape(form) if form.startswith("[") else rf"(?<!\w){re.escape(form)}(?!\w)"
                for form in forms
            )
        )
        return pattern.sub(lambda match: reverse_map[forms[match.group()]], text)

    def redact_messages(
        self,
        messages: list[ChatMessage],
    ) -> tuple[list[ChatMessage], ReverseMap]:
        """Redact PII from all messages, returning new message list + combined reverse map.

        All messages share one reverse map so placeholders are stable across
        the full prompt (context turns + new user turn).
        """
        counters: dict[str, int] = defaultdict(int)
        forward: dict[str, str] = {}
        reverse: ReverseMap = {}
        literals = " ".join(
            msg.content
            + (msg.reasoning_content or "")
            + " ".join(tc.arguments for tc in msg.tool_calls or [])
            for msg in messages
        )

        def clean(text: str) -> str:
            result = text
            for span in sorted(detect(text, lang=self.lang), key=lambda s: s.start, reverse=True):
                if span.text not in forward:
                    counters[span.kind] += 1
                    placeholder = f"[{span.kind}_{counters[span.kind]}]"
                    # Avoid treating a literal placeholder in the input as a generated one.
                    while placeholder in literals:
                        counters[span.kind] += 1
                        placeholder = f"[{span.kind}_{counters[span.kind]}]"
                    forward[span.text] = placeholder
                    reverse[placeholder] = span.text
                result = result[: span.start] + forward[span.text] + result[span.end :]
            return result

        redacted = [
            replace(
                msg,
                content=clean(msg.content),
                reasoning_content=clean(msg.reasoning_content) if msg.reasoning_content else None,
                tool_calls=[
                    replace(tc, arguments=_map_json(tc.arguments, clean)) for tc in msg.tool_calls
                ]
                if msg.tool_calls is not None
                else None,
            )
            for msg in messages
        ]
        return redacted, reverse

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
        return replace(
            response,
            content=clean,
            reasoning=self.reverse(response.reasoning, reverse_map) if response.reasoning else None,
            # Tool arguments get the tolerant restore: LLMs often garble placeholders there.
            tool_calls=[
                replace(
                    tc,
                    arguments=_map_json(
                        tc.arguments, lambda value: self._reverse_tolerant(value, reverse_map)
                    ),
                )
                for tc in response.tool_calls
            ],
        )


def _map_json(raw: str, transform: Callable[[str], str]) -> str:
    """Transform argument values without corrupting JSON escaping or protocol keys."""

    def walk(value: Any) -> Any:
        if isinstance(value, str):
            return transform(value)
        if isinstance(value, list):
            return [walk(item) for item in value]
        if isinstance(value, dict):
            return {key: walk(item) for key, item in value.items()}
        return value

    try:
        return json.dumps(walk(json.loads(raw)), ensure_ascii=False)
    except (ValueError, TypeError):
        return transform(raw)
