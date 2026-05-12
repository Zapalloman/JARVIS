"""Tests for routing override detection."""

from __future__ import annotations

from jarvis_core.router.override import RoutingOverride, extract_override

# ── @prefix form ──────────────────────────────────────────────────────────


def test_at_prefix_model_alias() -> None:
    r = extract_override("@kimi: analiza esta idea de negocio")
    assert r.provider_override == "openrouter"
    assert r.model_override == "moonshotai/kimi-k2"
    assert r.cli_backend is None
    assert r.cleaned_text == "analiza esta idea de negocio"
    assert r.active


def test_at_prefix_cli_alias() -> None:
    r = extract_override("@claude code: haz un proyecto Python")
    assert r.cli_backend == "claude"
    assert r.model_override is None
    assert r.cleaned_text == "haz un proyecto Python"
    assert r.active


def test_at_prefix_opencode() -> None:
    r = extract_override("@opencode: refactoriza este módulo")
    assert r.cli_backend == "opencode"
    assert r.cleaned_text == "refactoriza este módulo"


def test_at_prefix_unknown_alias() -> None:
    r = extract_override("@desconocido: haz algo")
    assert not r.active
    # Body is still stripped from the prefix.
    assert r.cleaned_text == "haz algo"


def test_at_prefix_haiku() -> None:
    r = extract_override("@haiku: qué hora es")
    assert r.model_override == "anthropic/claude-haiku-4-5-20251001"
    assert r.provider_override == "openrouter"
    assert r.cleaned_text == "qué hora es"


# ── Natural language — model override ─────────────────────────────────────


def test_nl_usa_kimi_para() -> None:
    r = extract_override(
        "oye, necesito que pienses una idea de negocio, usa kimi para procesar la idea"
    )
    assert r.has_model
    assert "kimi" in r.model_override  # type: ignore[operator]


def test_nl_usa_modelo_trigger() -> None:
    r = extract_override("usa kimi modelo para este análisis")
    assert r.has_model


def test_nl_hazlo_con_kimi() -> None:
    r = extract_override("hazlo con kimi, quiero la mejor respuesta")
    assert r.has_model


def test_nl_usando_haiku() -> None:
    r = extract_override("usando haiku, respóndeme rápido")
    assert r.has_model
    assert "haiku" in r.model_override  # type: ignore[operator]


def test_nl_no_false_positive() -> None:
    r = extract_override("qué hora es en Tokio")
    assert not r.active


def test_nl_no_false_positive_usa_in_sentence() -> None:
    # "usa" in a sentence not followed by a known model alias should NOT trigger
    r = extract_override("usa este script para limpiar los logs")
    assert not r.active


# ── Natural language — CLI backend ────────────────────────────────────────


def test_nl_hazlo_con_claude_code() -> None:
    r = extract_override("hazlo con claude code y haz el proyecto completo")
    assert r.has_cli
    assert r.cli_backend == "claude"


def test_nl_con_opencode() -> None:
    r = extract_override("con opencode, quiero que construyas la app")
    assert r.has_cli
    assert r.cli_backend == "opencode"


def test_nl_usa_claude_code() -> None:
    r = extract_override("usa claude code para esto")
    assert r.has_cli
    assert r.cli_backend == "claude"


# ── No override ───────────────────────────────────────────────────────────


def test_no_override_plain() -> None:
    r = extract_override("cuál es el capital de Francia")
    assert not r.active
    assert r.cleaned_text == "cuál es el capital de Francia"


def test_no_override_empty() -> None:
    r = extract_override("   ")
    assert not r.active


# ── RoutingOverride properties ────────────────────────────────────────────


def test_routing_override_has_model() -> None:
    r = RoutingOverride(
        model_override="m", provider_override="p", cli_backend=None, cleaned_text="t"
    )
    assert r.has_model
    assert not r.has_cli
    assert r.active


def test_routing_override_has_cli() -> None:
    r = RoutingOverride(
        model_override=None, provider_override=None, cli_backend="claude", cleaned_text="t"
    )
    assert r.has_cli
    assert not r.has_model
    assert r.active


def test_routing_override_inactive() -> None:
    r = RoutingOverride(
        model_override=None, provider_override=None, cli_backend=None, cleaned_text="t"
    )
    assert not r.active
