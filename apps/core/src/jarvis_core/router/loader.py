"""YAML loader for `router.yaml`.

Mirrors `jarvis_core.llm.registry`: Pydantic validates the file and produces
the runtime `RoutingMatrix` consumed by `policy.decide`. Bad input fails at
load time, not at first call.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, get_args

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator

from jarvis_core.llm.base import LLMProviderError
from jarvis_core.router.classifier import Difficulty, Sensitivity
from jarvis_core.router.policy import Budget, ExecutionTier, ProviderMeta, RoutingMatrix


class _ClassifierSpec(BaseModel):
    provider: str
    model: str | None = None


class _ProviderMetaSpec(BaseModel):
    is_local: bool = False
    zero_retention: bool = False
    cost_per_1m_tokens: float = 0.0


class _BudgetSpec(BaseModel):
    daily_token_cap: int | None = None


class _ModalitySpec(BaseModel):
    """Execution-modality policy (Phase 3g)."""

    # 3g.2 capability flag. While False, supervised-browser turns downgrade.
    supervised_browser_enabled: bool = False
    # Extra explicit cues, merged with `modality._DEFAULT_BROWSER_CUES`.
    browser_cues: list[str] = Field(default_factory=list)


class _ExecutionTierSpec(BaseModel):
    """One difficulty→model tier for CLI-delegation paths (Phase 5.0)."""

    backend: str
    model: str


class _RouterFile(BaseModel):
    """Schema for `config/router.yaml`."""

    classifier: _ClassifierSpec
    providers: dict[str, _ProviderMetaSpec]
    budget: _BudgetSpec = Field(default_factory=_BudgetSpec)
    matrix: dict[str, dict[str, list[str]]]
    tools_chain: list[str] = Field(default_factory=list)
    modality: _ModalitySpec = Field(default_factory=_ModalitySpec)
    execution_tiers: dict[str, _ExecutionTierSpec] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate(self) -> _RouterFile:
        valid_diffs = set(get_args(Difficulty))
        valid_sens = set(get_args(Sensitivity))
        diffs = set(self.matrix)
        if diffs != valid_diffs:
            raise ValueError(
                f"matrix difficulty rows must be exactly {sorted(valid_diffs)}; got {sorted(diffs)}"
            )
        for diff, row in self.matrix.items():
            row_keys = set(row)
            if row_keys != valid_sens:
                raise ValueError(
                    f"matrix[{diff!r}] sensitivity columns must be exactly "
                    f"{sorted(valid_sens)}; got {sorted(row_keys)}"
                )
            for sens, chain in row.items():
                if not chain:
                    raise ValueError(f"matrix[{diff!r}][{sens!r}] is empty")
                for name in chain:
                    if name not in self.providers:
                        raise ValueError(
                            f"matrix[{diff!r}][{sens!r}] references unknown "
                            f"provider {name!r}; known: {sorted(self.providers)}"
                        )
        if (
            self.classifier.provider not in {"rule_based", "hybrid"}
            and self.classifier.provider not in self.providers
        ):
            raise ValueError(
                f"classifier.provider {self.classifier.provider!r} not in providers; "
                f"known: {sorted(self.providers)}"
            )
        for name in self.tools_chain:
            if name not in self.providers:
                raise ValueError(
                    f"tools_chain references unknown provider {name!r}; "
                    f"known: {sorted(self.providers)}"
                )
        return self


def load_router_config(path: Path) -> RoutingMatrix:
    """Parse `router.yaml` into a `RoutingMatrix`. Raises `LLMProviderError`
    on bad input — same exception family as the LLM registry, so callers
    handle one error type for both configs."""
    try:
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise LLMProviderError(f"router config not found: {path}") from e
    except yaml.YAMLError as e:
        raise LLMProviderError(f"invalid YAML in {path}: {e}") from e
    if not isinstance(raw, dict):
        raise LLMProviderError(f"{path}: expected a mapping at the top level")
    try:
        file = _RouterFile.model_validate(raw)
    except ValidationError as e:
        raise LLMProviderError(f"{path}: {e}") from e

    rules: dict[tuple[Difficulty, Sensitivity], tuple[str, ...]] = {
        (diff, sens): tuple(chain)  # type: ignore[misc]
        for diff, row in file.matrix.items()
        for sens, chain in row.items()
    }
    providers = {
        name: ProviderMeta(
            name=name,
            is_local=spec.is_local,
            zero_retention=spec.zero_retention,
            cost_per_1m_tokens=spec.cost_per_1m_tokens,
        )
        for name, spec in file.providers.items()
    }
    return RoutingMatrix(
        rules=rules,
        providers=providers,
        classifier_provider=file.classifier.provider,
        classifier_model=file.classifier.model,
        default_budget=Budget(daily_token_cap=file.budget.daily_token_cap),
        tools_chain=tuple(file.tools_chain),
        supervised_browser_enabled=file.modality.supervised_browser_enabled,
        browser_cues=tuple(file.modality.browser_cues),
        execution_tiers={
            name: ExecutionTier(backend=spec.backend, model=spec.model)
            for name, spec in file.execution_tiers.items()
        },
    )
