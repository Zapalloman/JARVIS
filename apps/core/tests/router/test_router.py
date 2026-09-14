"""End-to-end router behavior: classify → decide → call (with fallback)."""

from __future__ import annotations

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
from jarvis_core.router.classifier import Classification, Classifier
from jarvis_core.router.policy import Budget, MatrixKey, ProviderMeta, RoutingMatrix
from jarvis_core.router.router import (
    ConsentRequiredError,
    Router,
    RouterError,
    RouterEvent,
)


class _AsyncAppender:
    def __init__(self, events: list[RouterEvent]) -> None:
        self._events = events

    async def __call__(self, event: RouterEvent) -> None:
        self._events.append(event)


def _collector() -> tuple[list[RouterEvent], _AsyncAppender]:
    """Returns (events_list, async_sink) — small helper because the audit sink
    is async-only and `list.append` is sync."""
    events: list[RouterEvent] = []
    return events, _AsyncAppender(events)


class _FakeProvider(LLMProvider):
    """In-memory provider that returns a canned answer or raises on demand."""

    def __init__(self, name: str, *, content: str = "ok", error: Exception | None = None) -> None:
        super().__init__(name=name, default_model=f"{name}-model")
        self._content = content
        self._error = error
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
    """Returns a fixed classification without calling any provider."""

    def __init__(self, classification: Classification) -> None:
        self._fixed = classification

    async def classify(self, text: str) -> Classification:
        del text  # fixed result regardless of input
        return self._fixed


def _matrix(
    chain: tuple[str, ...] = ("local", "cloud"),
) -> RoutingMatrix:
    return RoutingMatrix(
        rules={
            ("trivial", "technical-public"): chain,
            ("trivial", "personal-sensitive"): ("local",),
            ("trivial", "biometric"): ("local",),
            ("standard", "technical-public"): chain,
            ("standard", "personal-sensitive"): ("local", "cloud"),
            ("standard", "biometric"): ("local",),
            ("hard", "technical-public"): chain,
            ("hard", "personal-sensitive"): ("local", "cloud"),
            ("hard", "biometric"): ("local",),
        },
        providers={
            "local": ProviderMeta(name="local", is_local=True, zero_retention=True),
            "cloud": ProviderMeta(name="cloud", is_local=False, zero_retention=True),
        },
        classifier_provider="local",
        default_budget=Budget(daily_token_cap=None),
    )


def _classification() -> Classification:
    return Classification(
        difficulty="trivial",
        sensitivity="technical-public",
        rationale="hi",
    )


async def test_routes_to_primary_on_success() -> None:
    local = _FakeProvider("local", content="hola")
    cloud = _FakeProvider("cloud", content="hello")
    providers = {"local": local, "cloud": cloud}
    events, sink = _collector()

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_classification()),
        matrix=_matrix(),
        audit_sink=sink,
    )

    response, decision = await router.route([ChatMessage(role="user", content="hi")])

    assert response.content == "hola"
    assert response.provider == "local"
    assert decision.primary.provider_name == "local"
    assert local.calls == 1
    assert cloud.calls == 0
    kinds = [e.kind for e in events]
    assert kinds == ["classified", "decided", "attempt", "succeeded"]


async def test_falls_back_when_primary_errors() -> None:
    local = _FakeProvider("local", error=LLMProviderError("local down"))
    cloud = _FakeProvider("cloud", content="from cloud")
    providers = {"local": local, "cloud": cloud}
    events, sink = _collector()

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_classification()),
        matrix=_matrix(),
        audit_sink=sink,
    )

    response, _ = await router.route([ChatMessage(role="user", content="hi")])

    assert response.provider == "cloud"
    assert local.calls == 1
    assert cloud.calls == 1
    kinds = [e.kind for e in events]
    assert kinds == [
        "classified",
        "decided",
        "attempt",
        "failed",
        "attempt",
        "succeeded",
    ]


async def test_all_providers_failing_raises_router_error() -> None:
    local = _FakeProvider("local", error=LLMProviderError("local down"))
    cloud = _FakeProvider("cloud", error=LLMProviderError("cloud down"))
    providers = {"local": local, "cloud": cloud}
    events, sink = _collector()

    router = Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_classification()),
        matrix=_matrix(),
        audit_sink=sink,
    )

    with pytest.raises(RouterError, match="all providers failed"):
        await router.route([ChatMessage(role="user", content="hi")])

    assert events[-1].kind == "exhausted"


async def test_consent_required_raises_when_not_granted() -> None:
    """Personal-sensitive request with strict-local off and cloud first in chain
    must raise rather than silently call cloud."""
    local = _FakeProvider("local", content="local")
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

    with pytest.raises(ConsentRequiredError) as excinfo:
        await router.route([ChatMessage(role="user", content="resume mi mail")])

    assert excinfo.value.decision.primary.provider_name == "cloud"
    assert local.calls == 0
    assert cloud.calls == 0


async def test_consent_granted_proceeds_to_cloud() -> None:
    local = _FakeProvider("local", content="local")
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

    response, _ = await router.route(
        [ChatMessage(role="user", content="resume mi mail")],
        consent_granted=True,
    )
    assert response.provider == "cloud"


async def test_classifier_is_called_with_last_user_message() -> None:
    """If there are multiple turns, the classifier sees only the last user
    message — assistant turns shouldn't influence classification."""
    seen: list[str] = []

    class _Capturing(Classifier):
        def __init__(self) -> None:
            pass

        async def classify(self, text: str) -> Classification:
            seen.append(text)
            return _classification()

    local = _FakeProvider("local")
    router = Router(
        get_provider={"local": local}.__getitem__,
        classifier=_Capturing(),
        matrix=_matrix(chain=("local",)),
    )
    await router.route(
        [
            ChatMessage(role="user", content="hola"),
            ChatMessage(role="assistant", content="hola, ¿cómo estás?"),
            ChatMessage(role="user", content="cuéntame un chiste"),
        ]
    )
    assert seen == ["cuéntame un chiste"]


# ── Fase D #1: prefetch targets ──────────────────────────────────────────────


def _prefetch_matrix(
    *,
    classifier: str = "classifier",
    trivial_head: str | None = "chat",
    hard_head: str | None = "heavy",
    tools_head: str | None = "tools",
) -> RoutingMatrix:
    """Matrix with distinct providers per role so prefetch_targets is unambiguous.

    All non-role rows fall back to a local provider so the matrix stays valid.
    """
    names = {n for n in (classifier, trivial_head, hard_head, tools_head) if n}
    names.add("local")
    providers = {n: ProviderMeta(name=n, is_local=(n == "local")) for n in names}
    rules: dict[MatrixKey, tuple[str, ...]] = {
        ("trivial", "personal-sensitive"): ("local",),
        ("trivial", "biometric"): ("local",),
        ("standard", "technical-public"): ("local",),
        ("standard", "personal-sensitive"): ("local",),
        ("standard", "biometric"): ("local",),
        ("hard", "personal-sensitive"): ("local",),
        ("hard", "biometric"): ("local",),
    }
    if trivial_head is not None:
        rules[("trivial", "technical-public")] = (trivial_head,)
    if hard_head is not None:
        rules[("hard", "technical-public")] = (hard_head,)
    return RoutingMatrix(
        rules=rules,
        providers=providers,
        classifier_provider=classifier,
        tools_chain=(tools_head,) if tools_head is not None else (),
        default_budget=Budget(daily_token_cap=None),
    )


def _prefetch_router(matrix: RoutingMatrix) -> Router:
    providers: dict[str, _FakeProvider] = {}
    return Router(
        get_provider=providers.__getitem__,
        classifier=_FakeClassifier(_classification()),
        matrix=matrix,
    )


def test_prefetch_targets_collects_frequent_providers() -> None:
    """Targets = classifier + chat head + hard head + tools head, in order."""
    router = _prefetch_router(_prefetch_matrix())
    assert router.prefetch_targets() == ["classifier", "chat", "heavy", "tools"]


def test_prefetch_targets_dedupes_overlapping_roles() -> None:
    """When the classifier is also the chat head, it appears only once."""
    router = _prefetch_router(_prefetch_matrix(classifier="chat", trivial_head="chat"))
    assert router.prefetch_targets() == ["chat", "heavy", "tools"]


def test_prefetch_targets_without_tools_chain_or_hard() -> None:
    """Missing hard row / tools_chain just yield fewer targets."""
    router = _prefetch_router(_prefetch_matrix(hard_head=None, tools_head=None))
    assert router.prefetch_targets() == ["classifier", "chat"]


def test_execution_tier_exposed_from_matrix() -> None:
    from jarvis_core.router.policy import ExecutionTier

    matrix = _matrix()
    matrix = RoutingMatrix(
        rules=matrix.rules,
        providers=matrix.providers,
        classifier_provider=matrix.classifier_provider,
        execution_tiers={
            "light": ExecutionTier(backend="opencode", model="minimax-m3"),
            "heavy": ExecutionTier(backend="opencode", model="kimi-k2.6"),
        },
    )
    router = Router(
        get_provider=lambda name: _FakeProvider(name),
        classifier=_FakeClassifier(_classification()),
        matrix=matrix,
    )
    assert router.execution_tier("trivial").model == "minimax-m3"
    assert router.execution_tier("standard").model == "minimax-m3"
    assert router.execution_tier("hard").model == "kimi-k2.6"


def test_execution_tier_none_when_matrix_unset() -> None:
    router = Router(
        get_provider=lambda name: _FakeProvider(name),
        classifier=_FakeClassifier(_classification()),
        matrix=_matrix(),
    )
    assert router.execution_tier("hard") is None
