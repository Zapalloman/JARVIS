"""YAML → RoutingMatrix loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_core.llm.base import LLMProviderError
from jarvis_core.router.loader import load_router_config

_VALID_YAML = """\
classifier:
  provider: local
  model: tiny
providers:
  local:
    is_local: true
    zero_retention: true
  cloud:
    is_local: false
    zero_retention: true
    cost_per_1m_tokens: 0.5
budget:
  daily_token_cap: 10000
matrix:
  trivial:
    technical-public: [local, cloud]
    personal-sensitive: [local]
    biometric: [local]
  standard:
    technical-public: [local, cloud]
    personal-sensitive: [local, cloud]
    biometric: [local]
  hard:
    technical-public: [cloud, local]
    personal-sensitive: [local, cloud]
    biometric: [local]
"""


def _write(tmp_path: Path, content: str) -> Path:
    p = tmp_path / "router.yaml"
    p.write_text(content, encoding="utf-8")
    return p


def test_loads_valid_config(tmp_path: Path) -> None:
    matrix = load_router_config(_write(tmp_path, _VALID_YAML))
    assert matrix.classifier_provider == "local"
    assert matrix.classifier_model == "tiny"
    assert matrix.providers["cloud"].cost_per_1m_tokens == 0.5
    assert matrix.providers["local"].is_local is True
    assert matrix.default_budget.daily_token_cap == 10000
    assert matrix.rules[("hard", "technical-public")] == ("cloud", "local")
    assert matrix.rules[("trivial", "biometric")] == ("local",)


def test_missing_difficulty_row_is_rejected(tmp_path: Path) -> None:
    bad = _VALID_YAML.replace("  hard:\n", "  weird:\n")
    with pytest.raises(LLMProviderError, match="difficulty rows"):
        load_router_config(_write(tmp_path, bad))


def test_missing_sensitivity_column_is_rejected(tmp_path: Path) -> None:
    bad = _VALID_YAML.replace("    biometric: [local]\n", "", 1)
    with pytest.raises(LLMProviderError, match="sensitivity columns"):
        load_router_config(_write(tmp_path, bad))


def test_unknown_provider_in_chain_is_rejected(tmp_path: Path) -> None:
    bad = _VALID_YAML.replace("[local, cloud]", "[local, ghost]", 1)
    with pytest.raises(LLMProviderError, match=r"unknown.*provider"):
        load_router_config(_write(tmp_path, bad))


def test_classifier_must_be_known_provider(tmp_path: Path) -> None:
    bad = _VALID_YAML.replace("provider: local", "provider: nope", 1)
    with pytest.raises(LLMProviderError, match="classifier"):
        load_router_config(_write(tmp_path, bad))


def test_empty_chain_is_rejected(tmp_path: Path) -> None:
    bad = _VALID_YAML.replace("[local, cloud]", "[]", 1)
    with pytest.raises(LLMProviderError, match="is empty"):
        load_router_config(_write(tmp_path, bad))


def test_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(LLMProviderError, match="router config not found"):
        load_router_config(tmp_path / "nope.yaml")


def test_non_mapping_top_level(tmp_path: Path) -> None:
    p = _write(tmp_path, "- not\n- a\n- mapping\n")
    with pytest.raises(LLMProviderError, match="mapping at the top level"):
        load_router_config(p)


def test_invalid_yaml(tmp_path: Path) -> None:
    p = _write(tmp_path, "key: : value\n")
    with pytest.raises(LLMProviderError, match="invalid YAML"):
        load_router_config(p)


def test_loads_tools_chain(tmp_path: Path) -> None:
    content = _VALID_YAML + "tools_chain: [cloud, local]\n"
    matrix = load_router_config(_write(tmp_path, content))
    assert matrix.tools_chain == ("cloud", "local")


def test_tools_chain_empty_by_default(tmp_path: Path) -> None:
    matrix = load_router_config(_write(tmp_path, _VALID_YAML))
    assert matrix.tools_chain == ()


def test_tools_chain_unknown_provider_rejected(tmp_path: Path) -> None:
    content = _VALID_YAML + "tools_chain: [ghost]\n"
    with pytest.raises(LLMProviderError, match=r"tools_chain.*unknown provider"):
        load_router_config(_write(tmp_path, content))


def test_modality_defaults_when_omitted(tmp_path: Path) -> None:
    matrix = load_router_config(_write(tmp_path, _VALID_YAML))
    assert matrix.supervised_browser_enabled is False
    assert matrix.browser_cues == ()


def test_modality_block_is_loaded(tmp_path: Path) -> None:
    content = _VALID_YAML + (
        "modality:\n"
        "  supervised_browser_enabled: true\n"
        "  browser_cues: ['ábrelo en pantalla', 'enséñame']\n"
    )
    matrix = load_router_config(_write(tmp_path, content))
    assert matrix.supervised_browser_enabled is True
    assert matrix.browser_cues == ("ábrelo en pantalla", "enséñame")


def test_execution_tiers_defaults_empty(tmp_path: Path) -> None:
    matrix = load_router_config(_write(tmp_path, _VALID_YAML))
    assert matrix.execution_tiers == {}


def test_execution_tiers_loaded(tmp_path: Path) -> None:
    content = _VALID_YAML + (
        "execution_tiers:\n"
        "  light:   {backend: opencode, model: minimax-m3}\n"
        "  heavy:   {backend: opencode, model: kimi-k2.6}\n"
        "  premium: {backend: claude,   model: claude-sonnet-5}\n"
    )
    matrix = load_router_config(_write(tmp_path, content))
    assert matrix.execution_tiers["light"].backend == "opencode"
    assert matrix.execution_tiers["light"].model == "minimax-m3"
    assert matrix.execution_tiers["heavy"].model == "kimi-k2.6"
    assert matrix.execution_tiers["premium"].backend == "claude"
