"""Shadow routing advisor backed by TypeSafe Jev (System One decisions).

Jev answers typed questions (choice / noul) about a small state in one call.
Here it is evaluated *in shadow*: it sees the owner's request, never acts, and
its decision is logged next to the decision the current rule/kNN pipeline made,
so the two can be compared before Jev is trusted with routing.

Privacy contract (owner-approved pilot, off by default):
- Only the owner's current utterance (PII-redacted) plus boolean task state is
  sent. Page text, emails, memories, history and tool output are never sent.
- Biometric-tagged turns are skipped.
- The shadow log lives under ``data/`` (git-ignored) with 0600 permissions.

API: ``POST https://api.typesafe.ai/v1/systemone`` with ``state``, ``model``
and ``questions``; see https://docs.typesafe.ai/introduction/quickstart.
OpenRouter serves the same System One API at ``/api/v1/systemone`` (model
``typesafe/jev-1.13``), so an OpenRouter key works without a TypeSafe account.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from jarvis_core.redact.redactor import Redactor

_log = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://api.typesafe.ai/v1/systemone"
DEFAULT_MODEL = "jev-1.13.0"  # pinned; jev-latest may move under the pilot
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1/systemone"
OPENROUTER_MODEL = "typesafe/jev-1.13"
# OpenCode Go (the owner's flat plan) serves the same System One API.
OPENCODE_BASE_URL = "https://opencode.ai/zen/go/v1/systemone"
OPENCODE_MODEL = "jev-1.16"

# Shared label space for the pilot. The current pipeline is mapped onto the
# same labels (see ``current_labels``) so the comparison is field by field.
OPERATIONS: dict[str, str] = {
    "chat": "Conversation, opinions, explanations or general knowledge; no tool needed",
    "memory": "Save, correct, list or forget one of the owner's preferences",
    "browser_inspect": (
        "Look at a website or account (mail, calendar, YouTube) and tell what is there, "
        "e.g. which is the latest email, without opening a specific item"
    ),
    "browser_open": (
        "Open a website, account page or a specific item in the browser, or do something "
        "there: schedule a calendar event, fill a web form, reply from webmail"
    ),
    "browser_read": "Read or summarize the content of a page, email or document in the browser",
    "browser_search": "Search for something inside a website such as YouTube or Gmail",
    "documents": (
        "Answer from documents, notes or files the owner shared with the assistant before "
        "(its knowledge base)"
    ),
    "realtime": "Live public data: weather, prices, exchange rates, news, sports results",
    "action": (
        "Do something on the computer itself, not on a website: launch an app, files, "
        "run code, set volume"
    ),
}

QUESTIONS: dict[str, dict[str, Any]] = {
    "operation": {
        "type": "choice",
        "instructions": "What does the owner want Jarvis, their assistant, to do in this turn?",
        "criteria": OPERATIONS,
    },
    "negated": {
        "type": "noul",
        "instructions": (
            "The owner forbids, cancels or tells the assistant NOT to perform an action"
        ),
    },
    "reference": {
        "type": "noul",
        "instructions": (
            "The request points to an item already shown or discussed without naming it "
            "(e.g. 'open it', 'read that one', 'ábrelo', 'léemelo')"
        ),
    },
    "personal": {
        "type": "noul",
        "instructions": (
            "The request involves the owner's private accounts, messages, files, contacts "
            "or personal life"
        ),
    },
}


@dataclass(frozen=True)
class TurnState:
    """Boolean task state only — never page or message content."""

    browser_page_open: bool = False
    item_selected: bool = False


@dataclass
class JevDecision:
    operation: str | None = None
    operation_confidence: float | None = None
    negated: float | None = None
    reference: float | None = None
    personal: float | None = None
    latency_ms: float | None = None
    model: str | None = None
    input_tokens: int | None = None
    error: str | None = None
    status_code: int | None = None


def build_payload(
    text: str, state: TurnState, *, model: str = DEFAULT_MODEL, redactor: Redactor | None = None
) -> dict[str, Any]:
    """Pure request builder (unit-tested); applies PII redaction to the utterance."""
    redacted, _ = (redactor or Redactor()).redact(text)
    return {
        "model": model,
        "state": {
            "owner_request": redacted,
            "browser_page_open": state.browser_page_open,
            "item_selected": state.item_selected,
        },
        "questions": QUESTIONS,
    }


def parse_response(data: dict[str, Any]) -> JevDecision:
    answers = data.get("answers") or {}
    op = answers.get("operation") or {}
    choice = op.get("choice")

    def noul(key: str) -> float | None:
        value = (answers.get(key) or {}).get("noul")
        return float(value) if isinstance(value, int | float) else None

    return JevDecision(
        operation=choice if choice in OPERATIONS else None,
        operation_confidence=op.get("confidence"),
        negated=noul("negated"),
        reference=noul("reference"),
        personal=noul("personal"),
        model=data.get("model"),
        input_tokens=(data.get("usage") or {}).get("input_tokens"),
    )


class JevAdvisor:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        model: str = DEFAULT_MODEL,
        timeout: float = 2.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._timeout = timeout
        self._client = client or httpx.AsyncClient(timeout=timeout)
        self._redactor = Redactor()

    def _headers(self) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self._api_key}"}
        if urlparse(self._base_url).hostname == "opencode.ai":
            # OpenCode rejects requests without a session id; each call is its own.
            headers["User-Agent"] = "jarvis/0.1"
            headers["x-opencode-session"] = "jarvis-jev-" + uuid.uuid4().hex
        return headers

    async def decide(self, text: str, state: TurnState) -> JevDecision:
        payload = build_payload(text, state, model=self._model, redactor=self._redactor)
        started = time.monotonic()
        try:
            response = await self._client.post(
                self._base_url,
                json=payload,
                headers=self._headers(),
                timeout=self._timeout,
            )
            response.raise_for_status()
            decision = parse_response(response.json())
        except httpx.HTTPStatusError as exc:
            decision = JevDecision(error=type(exc).__name__, status_code=exc.response.status_code)
        except (httpx.HTTPError, ValueError) as exc:
            decision = JevDecision(error=type(exc).__name__)
        decision.latency_ms = round((time.monotonic() - started) * 1000, 1)
        return decision

    async def aclose(self) -> None:
        await self._client.aclose()


def current_labels(
    *,
    memory: bool,
    turn_operation: str,
    has_query: bool,
    needs_action_tool: bool,
    needs_realtime: bool,
) -> dict[str, Any]:
    """Map the existing pipeline's outputs onto the pilot's label space."""
    negated = turn_operation == "blocked"
    if memory:
        operation = "memory"
    elif turn_operation == "inspect":
        operation = "browser_inspect"
    elif turn_operation == "open":
        operation = "browser_open"
    elif turn_operation == "read":
        operation = "browser_read"
    elif turn_operation == "browse":
        operation = "browser_search" if has_query else "browser_open"
    elif needs_realtime:
        operation = "realtime"
    elif needs_action_tool:
        operation = "action"
    else:
        operation = "chat"
    return {"operation": operation, "negated": negated}


@dataclass
class RoutingShadow:
    """Fire-and-forget comparison logger. Never blocks or alters a turn."""

    advisor: JevAdvisor
    log_path: Path
    _tasks: set[asyncio.Task[None]] = field(default_factory=set)

    def observe(
        self,
        text: str,
        state: TurnState,
        current: dict[str, Any],
        *,
        session_id: str,
        biometric: bool = False,
    ) -> None:
        if biometric:
            return
        task = asyncio.get_running_loop().create_task(
            self._record(text, state, current, session_id)
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _record(
        self, text: str, state: TurnState, current: dict[str, Any], session_id: str
    ) -> None:
        try:
            decision = await self.advisor.decide(text, state)
            row = {
                "ts": datetime.now(UTC).isoformat(timespec="seconds"),
                "session": session_id,
                "text": text,
                "state": asdict(state),
                "current": current,
                "jev": asdict(decision),
            }
            await asyncio.to_thread(_append_private, self.log_path, row)
        except Exception:  # shadow must never surface into a turn
            _log.exception("jev shadow record failed")

    async def drain(self) -> None:
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def aclose(self) -> None:
        await self.drain()
        await self.advisor.aclose()


def _append_private(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


@dataclass(frozen=True)
class JevEndpoint:
    api_key: str
    base_url: str
    model: str


def resolve_jev_endpoint(
    typesafe_api_key: str | None,
    openrouter_api_key: str | None,
    opencode_api_key: str | None = None,
) -> JevEndpoint | None:
    """TypeSafe directly, then OpenCode Go, then OpenRouter: the first key that is set."""
    if typesafe_api_key:
        return JevEndpoint(typesafe_api_key, DEFAULT_BASE_URL, DEFAULT_MODEL)
    if opencode_api_key:
        return JevEndpoint(opencode_api_key, OPENCODE_BASE_URL, OPENCODE_MODEL)
    if openrouter_api_key:
        return JevEndpoint(openrouter_api_key, OPENROUTER_BASE_URL, OPENROUTER_MODEL)
    return None


def build_routing_shadow(
    *,
    enabled: bool,
    endpoint: JevEndpoint | None,
    log_path: Path,
    factory: Callable[..., JevAdvisor] = JevAdvisor,
) -> RoutingShadow | None:
    if not enabled:
        return None
    if endpoint is None:
        _log.warning(
            "JARVIS_JEV_SHADOW is on but none of TYPESAFE_API_KEY, OPENCODE_API_KEY or "
            "OPENROUTER_API_KEY "
            "is set; shadow disabled"
        )
        return None
    advisor = factory(endpoint.api_key, base_url=endpoint.base_url, model=endpoint.model)
    return RoutingShadow(advisor=advisor, log_path=log_path)


# ── Live routing (promoted from the pilot, owner-approved 2026-10-19) ──────

BROWSER_OPERATIONS = frozenset(
    {"browser_inspect", "browser_open", "browser_read", "browser_search"}
)
TOOL_OPERATIONS = frozenset({"documents", "action"})


@dataclass
class JevRouter:
    """Jev as the live semantic signal for browser intent.

    It only replaces the kNN browser-intent vote; deterministic rules still run
    first and win. A decision is usable only when Jev answered without error and
    its operation confidence reaches ``min_confidence``; otherwise callers fall
    back to the previous signal. One call per (session, utterance) is cached.

    Negation stays with the deterministic rule: Jev's ``negated`` also fires on
    constraints inside a task ("rellena el formulario… no lo envíes").
    """

    advisor: JevAdvisor
    min_confidence: float = 0.5
    # A rejected key (401/403) will not fix itself mid-run; transport errors
    # usually pass. While paused, callers get None at once instead of paying
    # a failing round-trip (up to the 2 s timeout) before every owner turn.
    auth_pause_s: float = 900.0
    error_pause_s: float = 60.0
    errors_before_pause: int = 2
    clock: Callable[[], float] = time.monotonic
    _cache: dict[tuple[str, str], JevDecision | None] = field(default_factory=dict)
    _paused_until: float = 0.0
    _inflight: dict[tuple[str, str], asyncio.Future[JevDecision | None]] = field(
        default_factory=dict
    )
    _consecutive_errors: int = 0

    def _note_outcome(self, decision: JevDecision) -> None:
        if decision.error is None:
            self._consecutive_errors = 0
            return
        self._consecutive_errors += 1
        if decision.status_code in (401, 403):
            self._paused_until = self.clock() + self.auth_pause_s
            _log.warning(
                "jev endpoint rejected the API key (HTTP %s); using the local "
                "browser-intent detector for %.0f min — renew the key",
                decision.status_code,
                self.auth_pause_s / 60,
            )
        elif self._consecutive_errors >= self.errors_before_pause:
            self._paused_until = self.clock() + self.error_pause_s
            self._consecutive_errors = 0
            _log.warning(
                "jev endpoint failing (%s); pausing it for %.0f s",
                decision.error,
                self.error_pause_s,
            )

    async def decide(self, text: str, state: TurnState, *, session_id: str) -> JevDecision | None:
        key = (session_id, text)
        if key in self._cache:
            return self._cache[key]
        if self.clock() < self._paused_until:
            return None
        # The orchestrator prefetches the decision while it loads context; a
        # second caller for the same turn waits for that call instead of
        # paying another round-trip.
        task = self._inflight.get(key)
        if task is None:
            task = asyncio.ensure_future(self._decide_uncached(key, text, state))
            self._inflight[key] = task
            task.add_done_callback(lambda _: self._inflight.pop(key, None))
        return await asyncio.shield(task)

    async def _decide_uncached(
        self, key: tuple[str, str], text: str, state: TurnState
    ) -> JevDecision | None:
        decision = await self.advisor.decide(text, state)
        self._note_outcome(decision)
        usable = (
            decision.error is None
            and decision.operation is not None
            and (decision.operation_confidence or 0.0) >= self.min_confidence
        )
        if not usable:
            _log.info(
                "jev routing fallback: error=%s confidence=%s",
                decision.error,
                decision.operation_confidence,
            )
        result = decision if usable else None
        if len(self._cache) > 64:
            self._cache.clear()
        self._cache[key] = result
        return result

    @staticmethod
    def wants_browser(decision: JevDecision) -> bool:
        return decision.operation in BROWSER_OPERATIONS

    @staticmethod
    def wants_tools(decision: JevDecision) -> bool:
        """Turns that need a non-browser tool (knowledge base, computer actions)."""
        return decision.operation in TOOL_OPERATIONS

    async def aclose(self) -> None:
        await self.advisor.aclose()


def build_jev_router(
    *,
    enabled: bool,
    endpoint: JevEndpoint | None,
    min_confidence: float = 0.5,
    timeout: float = 2.0,
    factory: Callable[..., JevAdvisor] = JevAdvisor,
) -> JevRouter | None:
    if not enabled:
        return None
    if endpoint is None:
        _log.warning(
            "JARVIS_JEV_ROUTING is on but none of TYPESAFE_API_KEY, OPENCODE_API_KEY or "
            "OPENROUTER_API_KEY "
            "is set; using the local browser-intent detector"
        )
        return None
    advisor = factory(
        endpoint.api_key, base_url=endpoint.base_url, model=endpoint.model, timeout=timeout
    )
    return JevRouter(advisor=advisor, min_confidence=min_confidence)
