"""Policy decisions across the matrix."""

from __future__ import annotations

import pytest

from jarvis_core.router.classifier import Classification, Difficulty, Sensitivity
from jarvis_core.router.policy import (
    Budget,
    ExecutionTier,
    PolicyError,
    ProviderMeta,
    RoutingMatrix,
    decide,
    execution_tier_for,
)


def _matrix(
    *,
    cap: int | None = None,
    chains: dict[tuple[Difficulty, Sensitivity], tuple[str, ...]] | None = None,
) -> RoutingMatrix:
    """Build a RoutingMatrix with sensible defaults for the tests."""
    default_chains: dict[tuple[Difficulty, Sensitivity], tuple[str, ...]] = {
        ("trivial", "technical-public"): ("local", "cloud"),
        ("trivial", "personal-sensitive"): ("local",),
        ("trivial", "biometric"): ("local",),
        ("standard", "technical-public"): ("local", "cloud"),
        ("standard", "personal-sensitive"): ("local", "cloud"),
        ("standard", "biometric"): ("local",),
        ("hard", "technical-public"): ("cloud", "local"),
        ("hard", "personal-sensitive"): ("local", "cloud"),
        ("hard", "biometric"): ("local",),
    }
    if chains is not None:
        default_chains.update(chains)
    return RoutingMatrix(
        rules=default_chains,
        providers={
            "local": ProviderMeta(name="local", is_local=True, zero_retention=True),
            "cloud": ProviderMeta(name="cloud", is_local=False, zero_retention=True),
        },
        classifier_provider="local",
        classifier_model=None,
        default_budget=Budget(daily_token_cap=cap),
    )


def _classification(diff: Difficulty, sens: Sensitivity) -> Classification:
    return Classification(difficulty=diff, sensitivity=sens, rationale="test")


@pytest.mark.parametrize(
    ("diff", "sens", "expected_primary"),
    [
        ("trivial", "technical-public", "local"),
        ("standard", "technical-public", "local"),
        ("hard", "technical-public", "cloud"),
    ],
)
def test_technical_public_uses_full_chain(
    diff: Difficulty, sens: Sensitivity, expected_primary: str
) -> None:
    decision = decide(
        _classification(diff, sens),
        _matrix(),
        strict_local_for_personal=True,
    )
    assert decision.primary.provider_name == expected_primary
    assert decision.primary.requires_consent is False
    assert decision.primary.requires_redaction is False


def test_strict_local_drops_cloud_for_personal() -> None:
    decision = decide(
        _classification("standard", "personal-sensitive"),
        _matrix(),
        strict_local_for_personal=True,
    )
    assert decision.primary.provider_name == "local"
    assert decision.fallbacks == ()
    assert decision.primary.requires_consent is False


def test_personal_sensitive_cloud_sets_consent_when_strict_off() -> None:
    decision = decide(
        _classification("standard", "personal-sensitive"),
        _matrix(),
        strict_local_for_personal=False,
    )
    # Local first, cloud as fallback — both flagged appropriately.
    assert decision.primary.provider_name == "local"
    assert decision.primary.requires_consent is False
    assert decision.fallbacks[0].provider_name == "cloud"
    assert decision.fallbacks[0].requires_consent is True
    assert decision.fallbacks[0].requires_redaction is True


def test_biometric_never_leaves_host() -> None:
    matrix = _matrix(
        chains={
            # Even if someone misconfigures cloud in the biometric row, policy
            # must filter it out.
            ("standard", "biometric"): ("local", "cloud"),
        }
    )
    decision = decide(
        _classification("standard", "biometric"),
        matrix,
        strict_local_for_personal=True,
    )
    assert decision.primary.provider_name == "local"
    assert decision.fallbacks == ()


def test_budget_exhausted_drops_cloud() -> None:
    matrix = _matrix(cap=100)
    decision = decide(
        _classification("hard", "technical-public"),
        matrix,
        budget=Budget(daily_tokens_used=200, daily_token_cap=100),
        strict_local_for_personal=True,
    )
    # Hard public chain was [cloud, local]; with cloud filtered, local is left.
    assert decision.primary.provider_name == "local"
    assert decision.fallbacks == ()


def test_budget_unlimited_allows_cloud() -> None:
    decision = decide(
        _classification("hard", "technical-public"),
        _matrix(),
        budget=Budget(daily_token_cap=None),
        strict_local_for_personal=True,
    )
    assert decision.primary.provider_name == "cloud"


def test_empty_chain_after_filters_raises() -> None:
    matrix = _matrix(
        chains={
            ("hard", "technical-public"): ("cloud",),
        },
        cap=50,
    )
    with pytest.raises(PolicyError, match="no acceptable providers"):
        decide(
            _classification("hard", "technical-public"),
            matrix,
            budget=Budget(daily_tokens_used=100, daily_token_cap=50),
            strict_local_for_personal=True,
        )


def test_unknown_provider_in_chain_is_skipped() -> None:
    matrix = _matrix(
        chains={
            ("trivial", "technical-public"): ("ghost", "local"),
        }
    )
    decision = decide(
        _classification("trivial", "technical-public"),
        matrix,
        strict_local_for_personal=True,
    )
    assert decision.primary.provider_name == "local"
    assert decision.fallbacks == ()


def _matrix_with_tools(tools_chain: tuple[str, ...] = ("cloud",)) -> RoutingMatrix:
    """Matrix with a tools_chain for tools_primary tests."""
    m = _matrix()
    return RoutingMatrix(
        rules=m.rules,
        providers={
            **m.providers,
            "tools": ProviderMeta(name="tools", is_local=False, zero_retention=True),
        },
        classifier_provider=m.classifier_provider,
        tools_chain=tools_chain,
    )


def _classification_with_tools(
    diff: Difficulty, sens: Sensitivity, needs_realtime: bool = False
) -> Classification:
    return Classification(
        difficulty=diff, sensitivity=sens, rationale="test", needs_realtime=needs_realtime
    )


def test_tools_primary_populated_when_needs_realtime() -> None:
    matrix = _matrix_with_tools(tools_chain=("tools",))
    decision = decide(
        _classification_with_tools("standard", "technical-public", needs_realtime=True),
        matrix,
    )
    assert decision.tools_primary is not None
    assert decision.tools_primary.provider_name == "tools"


def test_tools_primary_none_when_no_tools_needed() -> None:
    matrix = _matrix_with_tools(tools_chain=("tools",))
    decision = decide(
        _classification_with_tools("standard", "technical-public", needs_realtime=False),
        matrix,
    )
    assert decision.tools_primary is None


def test_tools_primary_none_when_no_tools_chain() -> None:
    matrix = _matrix()  # no tools_chain
    decision = decide(
        _classification_with_tools("standard", "technical-public", needs_realtime=True),
        matrix,
    )
    assert decision.tools_primary is None


def test_tools_primary_skips_cloud_for_biometric() -> None:
    matrix = _matrix_with_tools(tools_chain=("tools", "local"))
    decision = decide(
        _classification_with_tools("standard", "biometric", needs_realtime=True),
        matrix,
    )
    # Cloud "tools" provider must be skipped for biometric; local fallback used.
    assert decision.tools_primary is not None
    assert decision.tools_primary.provider_name == "local"


def test_tools_primary_none_when_budget_exhausted() -> None:
    matrix = _matrix_with_tools(tools_chain=("tools",))
    m = RoutingMatrix(
        rules=matrix.rules,
        providers=matrix.providers,
        classifier_provider=matrix.classifier_provider,
        tools_chain=matrix.tools_chain,
    )
    decision = decide(
        _classification_with_tools("standard", "technical-public", needs_realtime=True),
        m,
        budget=Budget(daily_tokens_used=200, daily_token_cap=100),
    )
    # "tools" is a cloud provider; with budget exhausted it should be skipped.
    assert decision.tools_primary is None


def test_missing_rule_raises() -> None:
    matrix = _matrix()
    # Mutate to remove a row.
    rules = dict(matrix.rules)
    del rules[("hard", "technical-public")]
    broken = RoutingMatrix(
        rules=rules,
        providers=matrix.providers,
        classifier_provider=matrix.classifier_provider,
    )
    with pytest.raises(PolicyError, match="no rule"):
        decide(
            _classification("hard", "technical-public"),
            broken,
            strict_local_for_personal=True,
        )


def test_execution_tier_maps_trivial_and_standard_to_light() -> None:
    tiers = {
        "light": ExecutionTier(backend="opencode", model="minimax-m3"),
        "heavy": ExecutionTier(backend="opencode", model="kimi-k2.6"),
    }
    assert execution_tier_for("trivial", tiers).model == "minimax-m3"
    assert execution_tier_for("standard", tiers).model == "minimax-m3"


def test_execution_tier_maps_hard_to_heavy() -> None:
    tiers = {
        "light": ExecutionTier(backend="opencode", model="minimax-m3"),
        "heavy": ExecutionTier(backend="opencode", model="kimi-k2.6"),
    }
    assert execution_tier_for("hard", tiers).model == "kimi-k2.6"


def test_execution_tier_none_when_unset() -> None:
    assert execution_tier_for("hard", {}) is None
