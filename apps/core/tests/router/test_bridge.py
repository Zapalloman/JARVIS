"""Conversational-bridge dispatch (Phase 1.4.1).

Covers:
- Immediate bridge reply + dispatched heavy task.
- No escalation when bridge is the policy primary.
- Heavy task succeeds in background and notifies subscribers.
- Heavy task fails through the chain → BridgeError on `result()`.
- Cancellation propagates to subscribers and `result()`.
- Timeout enforced on heavy call.
- Bridge provider failure falls back to synchronous heavy chain.
- ConsentRequiredError fires before any bridge call when needed.
- Audit events cover bridge_immediate / bridge_dispatched / bridge_completed.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
    Usage,
)
from jarvis_core.router.bridge import (
    BridgeError,
    BridgeOutcome,
    BridgeTimeoutError,
)
from jarvis_core.router.classifier import Classification, Classifier
from jarvis_core.router.policy import Budget, ProviderMeta, RoutingMatrix
from jarvis_core.router.router import (
    ConsentRequiredError,
    Router,
    RouterEvent,
)


class _AsyncAppender:
    def __init__(self, events: list[RouterEvent]) -> None:
        self._events = events

    async def __call__(self, event: RouterEvent) -> None:
        self._events.append(event)


def _collector() -> tuple[list[RouterEvent], _AsyncAppender]:
    events: list[RouterEvent] = []
    return events, _AsyncAppender(events)


class _FakeProvider(LLMProvider):
    """In-memory provider with a tunable delay for the bridge tests."""

    def __init__(
        self,
        name: str,
        *,
        content: str = "ok",
        error: Exception | None = None,
        delay: float = 0.0,
    ) -> None:
        super().__init__(name=name, default_model=f"{name}-model")
        self._content = content
        self._error = error
        self._delay = delay
        self.calls = 0

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        self.calls += 1
        if self._delay > 0:
            await asyncio.sleep(self._delay)
        if self._error is not None:
            raise self._error
        return ChatResponse(
            content=self._content,
            model=model or self.default_model,
            provider=self.name,
            usage=Usage(prompt_tokens=5, completion_tokens=2, total_tokens=7),
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True)

    async def aclose(self) -> None:
        return None


class _FakeClassifier(Classifier):
    def __init__(self, classification: Classification) -> None:
        self._fixed = classification

    async def classify(self, text: str) -> Classification:
        del text
        return self._fixed


def _matrix(
    *,
    public_chain: tuple[str, ...] = ("cloud", "local"),
    classifier_provider: str = "local",
) -> RoutingMatrix:
    return RoutingMatrix(
        rules={
            ("trivial", "technical-public"): public_chain,
            ("trivial", "personal-sensitive"): ("local",),
            ("trivial", "biometric"): ("local",),
            ("standard", "technical-public"): public_chain,
            ("standard", "personal-sensitive"): ("local", "cloud"),
            ("standard", "biometric"): ("local",),
            ("hard", "technical-public"): public_chain,
            ("hard", "personal-sensitive"): ("local", "cloud"),
            ("hard", "biometric"): ("local",),
        },
        providers={
            "local": ProviderMeta(name="local", is_local=True, zero_retention=True),
            "cloud": ProviderMeta(name="cloud", is_local=False, zero_retention=True),
        },
        classifier_provider=classifier_provider,
        default_budget=Budget(daily_token_cap=None),
    )


def _hard_public() -> Classification:
    return Classification(
        difficulty="hard",
        sensitivity="technical-public",
        rationale="hard public",
    )


def _trivial_public() -> Classification:
    return Classification(
        difficulty="trivial",
        sensitivity="technical-public",
        rationale="hi",
    )


async def test_bridge_returns_immediate_and_dispatches_heavy() -> None:
    """Hard public prompt: bridge (local) answers immediately, cloud runs in background."""
    local = _FakeProvider("local", content="bridge says hi")
    cloud = _FakeProvider("cloud", content="cloud's deep answer", delay=0.05)
    providers = {"local": local, "cloud": cloud}
    events, sink = _collector()

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_hard_public()),
        matrix=_matrix(public_chain=("cloud", "local")),
        audit_sink=sink,
    )

    reply = await router.route_with_bridge([ChatMessage(role="user", content="hard q")])

    assert reply.immediate.content == "bridge says hi"
    assert reply.immediate.provider == "local"
    assert reply.handle is not None
    assert reply.handle.provider_name == "cloud"
    assert reply.bridge_provider_name == "local"
    assert local.calls == 1  # only the bridge call so far
    # Heavy hasn't completed yet
    assert reply.handle.done is False

    heavy = await reply.handle.result()
    assert heavy.content == "cloud's deep answer"
    assert heavy.provider == "cloud"
    assert reply.handle.done is True
    assert cloud.calls == 1
    # Local still only called once (bridge), not as fallback
    assert local.calls == 1

    kinds = [e.kind for e in events]
    assert "bridge_immediate" in kinds
    assert "bridge_dispatched" in kinds
    # Heavy attempt + success
    # Both actual destinations are audited, including the bridge.
    assert kinds.count("attempt") == 2
    assert kinds.count("succeeded") == 2
    # Wait for the audit subscriber to record the terminal event
    await asyncio.sleep(0)
    kinds = [e.kind for e in events]
    assert "bridge_completed" in kinds


async def test_no_handle_when_bridge_is_primary() -> None:
    """Trivial public prompt with local first in chain → bridge IS the primary,
    no background work, handle is None."""
    local = _FakeProvider("local", content="just local")
    providers = {"local": local}
    events, sink = _collector()

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_trivial_public()),
        matrix=_matrix(public_chain=("local",)),
        audit_sink=sink,
    )

    reply = await router.route_with_bridge([ChatMessage(role="user", content="hi")])

    assert reply.handle is None
    assert reply.immediate.provider == "local"
    assert local.calls == 1
    kinds = [e.kind for e in events]
    assert "bridge_immediate" in kinds
    assert "bridge_dispatched" not in kinds


async def test_subscriber_receives_outcome_on_success() -> None:
    """An on_complete callback fires with a `succeeded` outcome."""
    local = _FakeProvider("local", content="bridge")
    cloud = _FakeProvider("cloud", content="cloud done")
    providers = {"local": local, "cloud": cloud}

    received: list[BridgeOutcome] = []

    async def on_complete(outcome: BridgeOutcome) -> None:
        received.append(outcome)

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_hard_public()),
        matrix=_matrix(public_chain=("cloud", "local")),
    )
    reply = await router.route_with_bridge(
        [ChatMessage(role="user", content="q")],
        on_complete=on_complete,
    )
    assert reply.handle is not None
    await reply.handle.result()
    # Subscriber fires after the handle settles
    await asyncio.sleep(0)
    assert len(received) == 1
    assert received[0].kind == "succeeded"
    assert received[0].provider_name == "cloud"
    assert received[0].response is not None
    assert received[0].response.content == "cloud done"


async def test_heavy_chain_failure_raises_bridge_error() -> None:
    """All heavy providers fail → handle.result() raises BridgeError; the
    immediate bridge reply was already returned."""
    local = _FakeProvider("local", content="bridge")
    cloud = _FakeProvider("cloud", error=LLMProviderError("cloud down"))
    providers = {"local": local, "cloud": cloud}

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_hard_public()),
        # Only cloud in chain, local is the bridge → skipped in heavy walk.
        matrix=_matrix(public_chain=("cloud",)),
    )
    reply = await router.route_with_bridge([ChatMessage(role="user", content="q")])

    assert reply.immediate.content == "bridge"
    assert reply.handle is not None
    with pytest.raises(BridgeError):
        await reply.handle.result()
    # The handle's recorded outcome reflects the failure.
    assert reply.handle.outcome is not None
    assert reply.handle.outcome.kind == "failed"


async def test_cancel_propagates_to_result_and_subscribers() -> None:
    """`cancel()` on the handle raises CancelledError on result() and notifies
    subscribers with a `cancelled` outcome."""
    local = _FakeProvider("local", content="bridge")
    cloud = _FakeProvider("cloud", content="never returns", delay=10.0)
    providers = {"local": local, "cloud": cloud}

    received: list[BridgeOutcome] = []

    async def on_complete(outcome: BridgeOutcome) -> None:
        received.append(outcome)

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_hard_public()),
        matrix=_matrix(public_chain=("cloud",)),
    )
    reply = await router.route_with_bridge(
        [ChatMessage(role="user", content="q")],
        on_complete=on_complete,
    )
    assert reply.handle is not None
    # Let the heavy task start
    await asyncio.sleep(0.01)
    reply.handle.cancel()
    with pytest.raises(asyncio.CancelledError):
        await reply.handle.result()
    await asyncio.sleep(0)
    assert len(received) == 1
    assert received[0].kind == "cancelled"


async def test_timeout_raises_bridge_timeout_error() -> None:
    """A timeout on the heavy call surfaces as BridgeTimeoutError on result()."""
    local = _FakeProvider("local", content="bridge")
    cloud = _FakeProvider("cloud", content="too slow", delay=1.0)
    providers = {"local": local, "cloud": cloud}

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_hard_public()),
        matrix=_matrix(public_chain=("cloud",)),
    )
    reply = await router.route_with_bridge(
        [ChatMessage(role="user", content="q")],
        timeout=0.05,
    )
    assert reply.handle is not None
    with pytest.raises(BridgeTimeoutError):
        await reply.handle.result()
    assert reply.handle.outcome is not None
    assert reply.handle.outcome.kind == "timed_out"


async def test_bridge_provider_failure_falls_back_to_sync_heavy() -> None:
    """If the bridge provider itself errors, we still return *something* by
    walking the heavy chain synchronously. handle is None in that case."""
    local = _FakeProvider("local", error=LLMProviderError("local down"))
    cloud = _FakeProvider("cloud", content="from cloud")
    providers = {"local": local, "cloud": cloud}
    events, sink = _collector()

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_hard_public()),
        matrix=_matrix(public_chain=("cloud", "local")),
        audit_sink=sink,
    )
    reply = await router.route_with_bridge([ChatMessage(role="user", content="q")])

    assert reply.handle is None
    assert reply.immediate.content == "from cloud"
    assert reply.immediate.provider == "cloud"
    assert reply.extras.get("bridge_status") == "fallback_to_sync"
    kinds = [e.kind for e in events]
    assert "bridge_failed" in kinds
    # The heavy walk happened synchronously after bridge failure
    assert "succeeded" in kinds


async def test_consent_required_blocks_bridge_call() -> None:
    """A personal-sensitive request that would require consent must not even
    trigger the bridge call until consent is granted."""
    local = _FakeProvider("local", content="bridge")
    cloud = _FakeProvider("cloud", content="cloud")
    providers = {"local": local, "cloud": cloud}

    matrix = RoutingMatrix(
        rules={
            ("hard", "personal-sensitive"): ("cloud", "local"),
            ("hard", "technical-public"): ("local",),
            ("hard", "biometric"): ("local",),
            ("standard", "personal-sensitive"): ("local",),
            ("standard", "technical-public"): ("local",),
            ("standard", "biometric"): ("local",),
            ("trivial", "personal-sensitive"): ("local",),
            ("trivial", "technical-public"): ("local",),
            ("trivial", "biometric"): ("local",),
        },
        providers={
            "local": ProviderMeta(name="local", is_local=True),
            "cloud": ProviderMeta(name="cloud", is_local=False, zero_retention=True),
        },
        classifier_provider="local",
    )

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(
            Classification(
                difficulty="hard",
                sensitivity="personal-sensitive",
                rationale="email",
            )
        ),
        matrix=matrix,
        strict_local_for_personal=False,
    )
    with pytest.raises(ConsentRequiredError):
        await router.route_with_bridge([ChatMessage(role="user", content="resume mi mail")])
    # No call to either provider
    assert local.calls == 0
    assert cloud.calls == 0


async def test_late_subscriber_still_fires() -> None:
    """Subscribers registered after the heavy task has settled receive the
    outcome immediately (scheduled on the loop)."""
    local = _FakeProvider("local", content="bridge")
    cloud = _FakeProvider("cloud", content="cloud done")
    providers = {"local": local, "cloud": cloud}

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_hard_public()),
        matrix=_matrix(public_chain=("cloud",)),
    )
    reply = await router.route_with_bridge([ChatMessage(role="user", content="q")])
    assert reply.handle is not None
    await reply.handle.result()
    # Now subscribe — should fire on next loop tick
    received: list[BridgeOutcome] = []

    async def late(outcome: BridgeOutcome) -> None:
        received.append(outcome)

    reply.handle.subscribe(late)
    await asyncio.sleep(0)
    assert len(received) == 1
    assert received[0].kind == "succeeded"
