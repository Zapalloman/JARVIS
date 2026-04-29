"""Policy decisions across the matrix."""

from __future__ import annotations

import pytest

from jarvis_core.router.classifier import Classification, Difficulty, Sensitivity
from jarvis_core.router.policy import (
    Budget,
    PolicyError,
    ProviderMeta,
    RoutingMatrix,
    decide,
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
