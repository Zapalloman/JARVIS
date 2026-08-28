"""Router orchestration: classify → decide → call (with fallback chain).

Two entry points:

- `Router.route(...)` — synchronous: one user message in, one provider
  response out. Used when the caller wants the final answer and is willing
  to wait for the policy's primary provider.
- `Router.route_with_bridge(...)` — Phase 1.4.1: every turn gets an
  immediate response from a fast/local "bridge" provider, and when the
  policy's primary differs from the bridge provider the heavy call is
  scheduled in the background as a `BridgeHandle`. Callers can subscribe
  to the handle, await its result, or cancel it.

Audit is **injected** rather than imported from `memory`. Tests pass a list to
collect events; the orchestrator (Phase 1.6) wires it to `MemoryManager`.
This keeps the router free of memory-layer dependencies.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
)
from jarvis_core.router.bridge import (
    BridgeCallback,
    BridgeHandle,
    BridgeReply,
)
from jarvis_core.router.classifier import (
    Classification,
    Difficulty,
    RequestClassifier,
)
from jarvis_core.router.policy import (
    Budget,
    ExecutionTier,
    ProviderChoice,
    RoutingDecision,
    RoutingMatrix,
    decide,
    execution_tier_for,
)

if TYPE_CHECKING:
    from jarvis_core.redact.redactor import Redactor

ProviderLookup = Callable[[str], LLMProvider]
AuditSink = Callable[["RouterEvent"], Awaitable[None]]

RouterEventKind = Literal[
    "classified",
    "decided",
    "consent_required",
    "attempt",
    "succeeded",
    "failed",
    "exhausted",
    "bridge_immediate",
    "bridge_dispatched",
    "bridge_completed",
    "bridge_failed",
    "bridge_cancelled",
    "bridge_timed_out",
]


@dataclass(frozen=True)
class RouterEvent:
    """Audit event emitted to the optional sink."""

    kind: RouterEventKind
    data: dict[str, Any] = field(default_factory=dict)


class RouterError(RuntimeError):
    """Raised when every provider in the chain failed."""


class ConsentRequiredError(RuntimeError):
    """Raised when the policy chose a provider that requires user consent and
    the caller has not granted it for this request.

    Carries the full `RoutingDecision` so the caller can show a prompt with
    the actual destination provider, then re-call with `consent_granted=True`.
    """

    def __init__(self, decision: RoutingDecision) -> None:
        super().__init__(
            f"consent required to route to {decision.primary.provider_name} "
            f"for {decision.classification.sensitivity}"
        )
        self.decision = decision


class Router:
    """Wires classifier + policy + provider lookup into one entry point."""

    def __init__(
        self,
        *,
        get_provider: ProviderLookup,
        classifier: RequestClassifier,
        matrix: RoutingMatrix,
        budget: Budget | None = None,
        strict_local_for_personal: bool = True,
        audit_sink: AuditSink | None = None,
        bridge_provider_name: str | None = None,
        bridge_model: str | None = None,
        bridge_timeout: float | None = None,
        redactor: Redactor | None = None,
    ) -> None:
        self._get_provider = get_provider
        self._classifier = classifier
        self._matrix = matrix
        self._budget = budget if budget is not None else matrix.default_budget
        self._strict_local = strict_local_for_personal
        self._audit_sink = audit_sink
        # Bridge provider defaults to the classifier's provider — both are
        # required to be small/fast/local, so reusing it keeps the wiring
        # simple. Callers can override per-Router instance.
        self._bridge_provider_name = bridge_provider_name or matrix.classifier_provider
        self._bridge_model = bridge_model
        self._bridge_timeout = bridge_timeout
        self._redactor = redactor

    @property
    def bridge_provider_name(self) -> str:
        return self._bridge_provider_name

    @property
    def supervised_browser_enabled(self) -> bool:
        """Phase 3g.2 capability flag, from `router.yaml` (`modality:`)."""
        return self._matrix.supervised_browser_enabled

    @property
    def browser_cues(self) -> tuple[str, ...]:
        """Extra explicit browser cues from `router.yaml` (`modality:`)."""
        return self._matrix.browser_cues

    def execution_tier(self, difficulty: Difficulty) -> ExecutionTier | None:
        """Resolve the CLI-delegation model tier for a difficulty (Phase 5.0).

        Maps trivial/standard → ``light``, hard → ``heavy``, from
        ``router.yaml`` `execution_tiers:`. Returns ``None`` when unset — the
        caller keeps its default model.
        """
        return execution_tier_for(difficulty, self._matrix.execution_tiers)

    async def classify_and_route(
        self,
        messages: list[ChatMessage],
        *,
        consent_granted: bool = False,
    ) -> tuple[RoutingDecision, ProviderChoice]:
        """Classify + decide without calling the provider.

        Returns `(decision, primary_choice)`. Use with `get_provider_for_choice()`
        to build a streaming pipeline without going through `route()`.
        Raises `ConsentRequiredError` when the primary needs consent.
        """
        last_user = _last_user_text(messages)
        classification = await self._classifier.classify(last_user)
        await self._emit("classified", classification=_classification_dict(classification))

        decision = decide(
            classification,
            self._matrix,
            budget=self._budget,
            strict_local_for_personal=self._strict_local,
        )
        await self._emit("decided", decision=_decision_dict(decision))

        if decision.primary.requires_consent and not consent_granted:
            await self._emit(
                "consent_required",
                provider=decision.primary.provider_name,
                sensitivity=classification.sensitivity,
            )
            raise ConsentRequiredError(decision)

        return decision, decision.primary

    def get_provider_for_choice(self, choice: ProviderChoice) -> LLMProvider:
        """Expose provider lookup for streaming consumers."""
        return self._get_provider(choice.provider_name)

    def get_provider_by_name(self, name: str) -> LLMProvider | None:
        """Return the provider registered under ``name``, or None if not found.

        Used by the orchestrator to apply model overrides requested by the
        user without crashing the turn when the provider is unavailable.
        """
        try:
            return self._get_provider(name)
        except Exception:
            return None

    def prefetch_targets(self) -> list[str]:
        """Names of the providers most likely to serve the first turns (Fase D #1).

        Used by ``Orchestrator.prewarm`` to open (and pool) each provider's
        TCP/TLS connection + auth ahead of the first user turn, so the turn
        doesn't pay the gateway handshake / cold-start. Order: classifier
        (bridge), default chat (trivial/technical-public head), heavy
        (hard/technical-public head), tools-chain head. Duplicates removed,
        order preserved. Returns an empty list when the matrix has no
        relevant entries.
        """
        seen: set[str] = set()
        targets: list[str] = []

        def _add(name: str | None) -> None:
            if name and name not in seen:
                seen.add(name)
                targets.append(name)

        _add(self._matrix.classifier_provider)
        trivial = self._matrix.rules.get(("trivial", "technical-public"))
        if trivial:
            _add(trivial[0])
        hard = self._matrix.rules.get(("hard", "technical-public"))
        if hard:
            _add(hard[0])
        if self._matrix.tools_chain:
            _add(self._matrix.tools_chain[0])
        return targets

    async def route(
        self,
        messages: list[ChatMessage],
        *,
        consent_granted: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> tuple[ChatResponse, RoutingDecision]:
        """Classify the latest user turn and call the chosen provider.

        Falls back through `decision.fallbacks` on `LLMProviderError`. Raises
        `ConsentRequiredError` when the primary needs consent and `consent_granted`
        is False. Raises `RouterError` if every provider in the chain failed.
        """
        last_user = _last_user_text(messages)
        classification = await self._classifier.classify(last_user)
        await self._emit("classified", classification=_classification_dict(classification))

        decision = decide(
            classification,
            self._matrix,
            budget=self._budget,
            strict_local_for_personal=self._strict_local,
        )
        await self._emit("decided", decision=_decision_dict(decision))

        if decision.primary.requires_consent and not consent_granted:
            await self._emit(
                "consent_required",
                provider=decision.primary.provider_name,
                sensitivity=classification.sensitivity,
            )
            raise ConsentRequiredError(decision)

        chain: tuple[ProviderChoice, ...] = (decision.primary, *decision.fallbacks)
        last_error: Exception | None = None
        for choice in chain:
            await self._emit(
                "attempt",
                provider=choice.provider_name,
                requires_redaction=choice.requires_redaction,
            )
            try:
                response = await self._call_provider(choice, messages, max_tokens, temperature)
            except LLMProviderError as e:
                last_error = e
                await self._emit(
                    "failed",
                    provider=choice.provider_name,
                    error=str(e),
                )
                continue
            await self._emit(
                "succeeded",
                provider=choice.provider_name,
                model=response.model,
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
            )
            return response, decision

        await self._emit("exhausted", attempts=[c.provider_name for c in chain])
        raise RouterError(
            f"all providers failed for {decision.classification.difficulty}"
            f"/{decision.classification.sensitivity}: {last_error}"
        ) from last_error

    async def classify_and_get_provider(
        self,
        messages: list[ChatMessage],
        *,
        consent_granted: bool = False,
    ) -> tuple[RoutingDecision, LLMProvider, str | None]:
        """Classify + decide + emit attempt event, then return the provider.

        Returns `(decision, provider, model)`. Intended for callers that need
        to call the provider themselves (e.g. with tool schemas) while still
        going through the audit path.

        The caller is responsible for emitting the `succeeded` / `failed`
        events via the audit sink (passed through `decision`). We emit
        `classified`, `decided`, and `attempt` here.
        """
        decision, choice = await self.classify_and_route(messages, consent_granted=consent_granted)
        await self._emit(
            "attempt",
            provider=choice.provider_name,
            requires_redaction=choice.requires_redaction,
        )
        return decision, self._get_provider(choice.provider_name), choice.model

    async def emit_succeeded(self, response: ChatResponse, decision: RoutingDecision) -> None:
        """Emit the `succeeded` audit event for a completed tool-loop call."""
        await self._emit(
            "succeeded",
            provider=response.provider,
            model=response.model,
            prompt_tokens=response.usage.prompt_tokens,
            completion_tokens=response.usage.completion_tokens,
        )

    async def route_with_bridge(
        self,
        messages: list[ChatMessage],
        *,
        consent_granted: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
        on_complete: BridgeCallback | None = None,
        timeout: float | None = None,  # noqa: ASYNC109 - mirrors public API; internal wait_for handles it
    ) -> BridgeReply:
        """Conversational-bridge dispatch.

        Always calls the bridge (fast, local) provider synchronously so the
        user gets an immediate response. When the policy's primary differs
        from the bridge provider, the heavier call is scheduled in the
        background and returned as `BridgeReply.handle`.

        The bridge provider is called *outside* the policy chain — it is the
        UX guarantee, not a routed choice. Cost / sensitivity are still
        respected for the *heavy* path because it goes through the same
        policy and consent checks as `route()`.

        Raises `ConsentRequiredError` when the heavy primary needs consent
        and `consent_granted=False`. The bridge response is *not* produced
        in that case — the caller must surface the consent prompt before
        any local response leaks context that would later need to escalate.
        """
        last_user = _last_user_text(messages)
        classification = await self._classifier.classify(last_user)
        await self._emit("classified", classification=_classification_dict(classification))

        decision = decide(
            classification,
            self._matrix,
            budget=self._budget,
            strict_local_for_personal=self._strict_local,
        )
        await self._emit("decided", decision=_decision_dict(decision))

        if decision.primary.requires_consent and not consent_granted:
            await self._emit(
                "consent_required",
                provider=decision.primary.provider_name,
                sensitivity=classification.sensitivity,
            )
            raise ConsentRequiredError(decision)

        bridge_provider = self._get_provider(self._bridge_provider_name)
        try:
            immediate = await bridge_provider.chat(
                messages,
                model=self._bridge_model,
                max_tokens=max_tokens,
                temperature=temperature,
            )
        except LLMProviderError as e:
            # The bridge is the UX guarantee; if it's down we walk the heavy
            # chain synchronously so the user still gets *something*.
            await self._emit(
                "bridge_failed",
                provider=self._bridge_provider_name,
                error=str(e),
            )
            response = await self._run_heavy_chain(messages, decision, max_tokens, temperature)
            return BridgeReply(
                immediate=response,
                decision=decision,
                handle=None,
                bridge_provider_name=self._bridge_provider_name,
                extras={"bridge_status": "fallback_to_sync"},
            )

        await self._emit(
            "bridge_immediate",
            provider=self._bridge_provider_name,
            model=immediate.model,
        )

        # No escalation needed when the bridge IS the policy primary AND there
        # are no fallbacks pointing at heavier providers. We escalate whenever
        # the primary differs from the bridge — that is the explicit signal
        # that policy wants something the bridge can't give alone.
        if decision.primary.provider_name == self._bridge_provider_name:
            return BridgeReply(
                immediate=immediate,
                decision=decision,
                handle=None,
                bridge_provider_name=self._bridge_provider_name,
            )

        effective_timeout = timeout if timeout is not None else self._bridge_timeout
        heavy_coro = self._run_heavy_chain(messages, decision, max_tokens, temperature)
        handle = BridgeHandle(
            heavy_coro,
            provider_name=decision.primary.provider_name,
            timeout=effective_timeout,
        )
        handle.subscribe(self._handle_outcome_audit)
        if on_complete is not None:
            handle.subscribe(on_complete)
        await self._emit(
            "bridge_dispatched",
            primary=decision.primary.provider_name,
            fallbacks=[c.provider_name for c in decision.fallbacks],
            timeout=effective_timeout,
        )
        return BridgeReply(
            immediate=immediate,
            decision=decision,
            handle=handle,
            bridge_provider_name=self._bridge_provider_name,
        )

    async def _run_heavy_chain(
        self,
        messages: list[ChatMessage],
        decision: RoutingDecision,
        max_tokens: int | None,
        temperature: float | None,
    ) -> ChatResponse:
        """Walk the heavy provider chain in the background.

        Skips the bridge provider if it appears in the chain (it has already
        produced the immediate reply). Emits the same audit events as the
        sync path so a downstream observer cannot tell they came from the
        background dispatch.
        """
        chain: tuple[ProviderChoice, ...] = (decision.primary, *decision.fallbacks)
        last_error: Exception | None = None
        for choice in chain:
            if choice.provider_name == self._bridge_provider_name:
                continue
            await self._emit(
                "attempt",
                provider=choice.provider_name,
                requires_redaction=choice.requires_redaction,
            )
            try:
                response = await self._call_provider(choice, messages, max_tokens, temperature)
            except LLMProviderError as e:
                last_error = e
                await self._emit(
                    "failed",
                    provider=choice.provider_name,
                    error=str(e),
                )
                continue
            await self._emit(
                "succeeded",
                provider=choice.provider_name,
                model=response.model,
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
            )
            return response

        await self._emit("exhausted", attempts=[c.provider_name for c in chain])
        raise RouterError(
            f"all heavy providers failed for {decision.classification.difficulty}"
            f"/{decision.classification.sensitivity}: {last_error}"
        ) from last_error

    async def _call_provider(
        self,
        choice: ProviderChoice,
        messages: list[ChatMessage],
        max_tokens: int | None,
        temperature: float | None,
    ) -> ChatResponse:
        """Call the provider, applying PII redaction when required.

        Redaction is applied only when `choice.requires_redaction` is True
        AND a `Redactor` was injected at construction time. The reverse map
        is ephemeral — created per call and discarded after the response is
        de-redacted so no placeholder state leaks between turns.
        """
        redacted_messages = messages
        reverse_map: dict[str, str] = {}
        if choice.requires_redaction and self._redactor is not None:
            redacted_messages, reverse_map = self._redactor.redact_messages(messages)

        provider = self._get_provider(choice.provider_name)
        response = await provider.chat(
            redacted_messages,
            model=choice.model,
            max_tokens=max_tokens,
            temperature=temperature,
        )

        if reverse_map and self._redactor is not None:
            response = self._redactor.reverse_response(response, reverse_map)
        return response

    async def _handle_outcome_audit(self, outcome: Any) -> None:
        """Subscriber wired by `route_with_bridge` so the audit sink sees the
        terminal state of every background heavy call."""
        kind_map = {
            "succeeded": "bridge_completed",
            "failed": "bridge_failed",
            "cancelled": "bridge_cancelled",
            "timed_out": "bridge_timed_out",
        }
        event_kind = kind_map.get(outcome.kind, "bridge_failed")
        data: dict[str, Any] = {"provider": outcome.provider_name}
        if outcome.error is not None:
            data["error"] = str(outcome.error)
        if outcome.response is not None:
            data["model"] = outcome.response.model
        await self._emit(event_kind, **data)  # type: ignore[arg-type]

    async def _emit(self, kind: RouterEventKind, **data: Any) -> None:
        if self._audit_sink is None:
            return
        await self._audit_sink(RouterEvent(kind=kind, data=data))


def _last_user_text(messages: list[ChatMessage]) -> str:
    for m in reversed(messages):
        if m.role == "user":
            return m.content
    return ""


def _classification_dict(c: Classification) -> dict[str, Any]:
    return {
        "difficulty": c.difficulty,
        "sensitivity": c.sensitivity,
        "rationale": c.rationale,
    }


def _decision_dict(d: RoutingDecision) -> dict[str, Any]:
    def _choice(c: ProviderChoice) -> dict[str, Any]:
        return {
            "provider": c.provider_name,
            "model": c.model,
            "requires_consent": c.requires_consent,
            "requires_redaction": c.requires_redaction,
            "reason": c.reason,
        }

    return {
        "primary": _choice(d.primary),
        "fallbacks": [_choice(c) for c in d.fallbacks],
    }
