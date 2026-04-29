"""Router orchestration: classify → decide → call (with fallback chain).

The router is **synchronous** at this stage (Phase 1.4): one user message in,
one provider response out. The conversational-bridge async dispatch — fast
local model answering immediately while a heavier provider runs in the
background — lives in Phase 1.4.1.

Audit is **injected** rather than imported from `memory`. Tests pass a list to
collect events; the orchestrator (Phase 1.6) wires it to `MemoryManager`.
This keeps the router free of memory-layer dependencies.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
)
from jarvis_core.router.classifier import Classification, Classifier
from jarvis_core.router.policy import (
    Budget,
    ProviderChoice,
    RoutingDecision,
    RoutingMatrix,
    decide,
)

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
        classifier: Classifier,
        matrix: RoutingMatrix,
        budget: Budget | None = None,
        strict_local_for_personal: bool = True,
        audit_sink: AuditSink | None = None,
    ) -> None:
        self._get_provider = get_provider
        self._classifier = classifier
        self._matrix = matrix
        self._budget = budget if budget is not None else matrix.default_budget
        self._strict_local = strict_local_for_personal
        self._audit_sink = audit_sink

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
                provider = self._get_provider(choice.provider_name)
                response = await provider.chat(
                    messages,
                    model=choice.model,
                    max_tokens=max_tokens,
                    temperature=temperature,
                )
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
