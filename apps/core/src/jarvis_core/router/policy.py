"""Routing policy.

Pure function over `(classification, matrix, budget, strict_local) → decision`.
No I/O, no provider construction — that's the registry's job. Easy to test
with synthetic inputs, easy to reason about.

Rules (in evaluation order):

1. **Biometric content never leaves the host.** Any non-local provider in the
   matrix row for `biometric` is silently dropped. ADR 0004 §1.
2. **Strict-local mode** (`JARVIS_STRICT_LOCAL_FOR_PERSONAL=true`, the default
   per `Settings`): drops non-local providers from `personal-sensitive` rows.
3. **Budget exhausted**: drops non-local providers from any row.
4. The remaining chain's first entry is the primary; the rest are fallbacks.
5. **Consent + redaction flags** are set on each `ProviderChoice` whose
   provider is non-local AND the request is personal-sensitive. The router
   enforces consent; the redactor (Phase 1.4.2) enforces redaction.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from jarvis_core.router.classifier import Classification, Difficulty, Sensitivity

MatrixKey = tuple[Difficulty, Sensitivity]


class PolicyError(RuntimeError):
    """Raised when no provider survives the policy filters for a request."""


@dataclass(frozen=True)
class ProviderMeta:
    """Routing-relevant metadata for one provider.

    Lives in `router.yaml` rather than `providers.yaml` so the transport
    config stays thin and routing semantics are explicit in one place.
    """

    name: str
    is_local: bool = False
    zero_retention: bool = False
    cost_per_1m_tokens: float = 0.0


@dataclass(frozen=True)
class Budget:
    """Daily token budget for cloud egress.

    1.4 keeps this as a stub: the router accepts and propagates a `Budget` but
    does not yet account tokens against it. Real tracking lands later — at
    which point the policy already filters cloud out when `allows_cloud()`
    returns False.
    """

    daily_tokens_used: int = 0
    daily_token_cap: int | None = None

    def allows_cloud(self) -> bool:
        if self.daily_token_cap is None:
            return True
        return self.daily_tokens_used < self.daily_token_cap


@dataclass(frozen=True)
class ProviderChoice:
    """One attempt: which provider, optional model override, and the policy
    flags the router must honor before / after the call."""

    provider_name: str
    model: str | None = None
    requires_consent: bool = False
    requires_redaction: bool = False
    reason: str = ""


@dataclass(frozen=True)
class ExecutionTier:
    """A difficulty→model mapping for the CLI-delegation paths (Phase 5.0).

    ``backend`` names the CLI runner (``opencode``/``claude``); ``model`` is the
    model id pinned *before* the task runs — the delegating code (cli_agent,
    coding backends) never leaves the choice to a default.
    """

    backend: str
    model: str


# Difficulty → tier name (config keys in `router.yaml` `execution_tiers:`).
_TIER_FOR_DIFFICULTY: dict[Difficulty, str] = {
    "trivial": "light",
    "standard": "light",
    "hard": "heavy",
}


def execution_tier_for(
    difficulty: Difficulty, tiers: dict[str, ExecutionTier]
) -> ExecutionTier | None:
    """Resolve the execution tier for a difficulty, or ``None`` when unset."""
    return tiers.get(_TIER_FOR_DIFFICULTY.get(difficulty, "light"))


@dataclass(frozen=True)
class RoutingDecision:
    """The full routing outcome for one request."""

    classification: Classification
    primary: ProviderChoice
    fallbacks: tuple[ProviderChoice, ...] = ()
    # Non-None when classification.needs_realtime=True and a tools_chain is configured.
    # Legacy: kept for matrix-driven tool routing. With opencode delegation
    # active, the orchestrator bypasses this and calls cli_agent directly.
    tools_primary: ProviderChoice | None = None


@dataclass(frozen=True)
class RoutingMatrix:
    """The compiled routing table loaded from `router.yaml`."""

    rules: dict[MatrixKey, tuple[str, ...]]
    providers: dict[str, ProviderMeta]
    classifier_provider: str
    classifier_model: str | None = None
    default_budget: Budget = field(default_factory=Budget)
    # Ordered provider chain used for tool-executing turns (needs_realtime=True).
    # When empty, tool turns fall back to the normal chat chain.
    tools_chain: tuple[str, ...] = ()
    # Execution-modality policy (Phase 3g, orthogonal to the model matrix above).
    # `supervised_browser_enabled` is the 3g.2 capability flag: while False the
    # selector downgrades supervised-browser turns to fast_api/web.
    supervised_browser_enabled: bool = False
    # Extra explicit "watch me in the browser" cues, merged with the built-in set.
    browser_cues: tuple[str, ...] = ()
    # Difficulty→model tiers for CLI-delegation paths (Phase 5.0): keyed by
    # tier name ("light"/"heavy"/"premium") as declared in `router.yaml`.
    execution_tiers: dict[str, ExecutionTier] = field(default_factory=dict)


def decide(
    classification: Classification,
    matrix: RoutingMatrix,
    *,
    budget: Budget | None = None,
    strict_local_for_personal: bool = True,
) -> RoutingDecision:
    """Choose a provider chain for `classification`.

    Raises `PolicyError` if every candidate is filtered out (e.g. strict-local
    is on, the matrix row only listed cloud providers, and there's no local
    fallback).
    """
    key: MatrixKey = (classification.difficulty, classification.sensitivity)
    raw_chain = matrix.rules.get(key)
    if not raw_chain:
        raise PolicyError(f"no rule for classification {key}")

    effective_budget = budget if budget is not None else matrix.default_budget
    cloud_allowed_by_budget = effective_budget.allows_cloud()

    filtered: list[str] = []
    for name in raw_chain:
        meta = matrix.providers.get(name)
        if meta is None:
            # Unknown provider in matrix — skip rather than raise. The YAML
            # validator catches outright typos at load time; this guards
            # against in-flight registry edits.
            continue
        if not meta.is_local:
            if classification.sensitivity == "biometric":
                continue
            if classification.sensitivity == "personal-sensitive" and strict_local_for_personal:
                continue
            if classification.sensitivity == "personal-sensitive" and not meta.zero_retention:
                continue
            if not cloud_allowed_by_budget:
                continue
        filtered.append(name)

    if not filtered:
        raise PolicyError(
            f"no acceptable providers after policy filters for {key} "
            f"(strict_local={strict_local_for_personal}, "
            f"cloud_budget_ok={cloud_allowed_by_budget})"
        )

    choices = tuple(_make_choice(name, matrix, classification) for name in filtered)

    # tools_primary: best tool-capable provider for turns that need execution
    # (realtime search OR local action tools). Uses the tools_chain so Kimi K2.6
    # (verified clean tool_calls) handles both paths instead of Scout/Llama which
    # sometimes emits phantom text tool calls.
    tools_primary: ProviderChoice | None = None
    if (classification.needs_realtime or classification.needs_action_tool) and matrix.tools_chain:
        for name in matrix.tools_chain:
            meta = matrix.providers.get(name)
            if meta is None:
                continue
            if classification.sensitivity == "biometric" and not meta.is_local:
                continue
            if (
                classification.sensitivity == "personal-sensitive"
                and not meta.is_local
                and (strict_local_for_personal or not meta.zero_retention)
            ):
                continue
            if not meta.is_local and not cloud_allowed_by_budget:
                continue
            tools_primary = _make_choice(name, matrix, classification)
            break

    return RoutingDecision(
        classification=classification,
        primary=choices[0],
        fallbacks=choices[1:],
        tools_primary=tools_primary,
    )


def _make_choice(
    name: str,
    matrix: RoutingMatrix,
    classification: Classification,
) -> ProviderChoice:
    meta = matrix.providers[name]
    needs_consent = (not meta.is_local) and classification.sensitivity == "personal-sensitive"
    needs_redact = needs_consent  # same trigger; redactor implements the action
    if meta.is_local:
        reason = f"local provider for {classification.sensitivity}/{classification.difficulty}"
    else:
        reason = (
            f"cloud escalation for {classification.sensitivity}/{classification.difficulty} "
            f"(zero_retention={meta.zero_retention})"
        )
    return ProviderChoice(
        provider_name=name,
        model=None,
        requires_consent=needs_consent,
        requires_redaction=needs_redact,
        reason=reason,
    )
