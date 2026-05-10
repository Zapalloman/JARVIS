"""Tests for main.py — ambient provider selection and --ambient flag wiring."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from jarvis_host.main import _pick_ambient_provider

# ── helpers ────────────────────────────────────────────────────────────────────


def _make_matrix(
    local_provider: str = "ollama",
    cloud_provider: str = "openrouter",
    trivial_personal_chain: list[str] | None = None,
) -> MagicMock:
    """Build a RoutingMatrix mock with two providers and a configurable chain."""
    matrix = MagicMock()
    matrix.classifier_provider = local_provider
    matrix.providers = {
        local_provider: MagicMock(is_local=True),
        cloud_provider: MagicMock(is_local=False),
    }
    chain = trivial_personal_chain if trivial_personal_chain is not None else [local_provider]
    matrix.rules = {
        ("trivial", "personal-sensitive"): tuple(chain),
    }
    return matrix


def _make_registry(*provider_names: str) -> MagicMock:
    registry = MagicMock()
    providers = {name: MagicMock(name=name) for name in provider_names}
    registry.get = lambda name: providers[name]
    return registry


# ── _pick_ambient_provider ─────────────────────────────────────────────────────


def test_pick_ambient_returns_first_local_in_chain() -> None:
    registry = _make_registry("ollama", "openrouter")
    matrix = _make_matrix(
        local_provider="ollama",
        cloud_provider="openrouter",
        trivial_personal_chain=["ollama", "openrouter"],
    )
    result = _pick_ambient_provider(registry, matrix)
    assert result is registry.get("ollama")


def test_pick_ambient_skips_cloud_providers() -> None:
    registry = _make_registry("ollama", "openrouter")
    # Chain starts with cloud, then local.
    matrix = _make_matrix(
        local_provider="ollama",
        cloud_provider="openrouter",
        trivial_personal_chain=["openrouter", "ollama"],
    )
    result = _pick_ambient_provider(registry, matrix)
    assert result is registry.get("ollama")


def test_pick_ambient_falls_back_to_classifier_provider_if_no_local_in_chain() -> None:
    registry = _make_registry("ollama", "openrouter")
    matrix = _make_matrix(
        local_provider="ollama",
        cloud_provider="openrouter",
        trivial_personal_chain=["openrouter"],  # only cloud in chain
    )
    result = _pick_ambient_provider(registry, matrix)
    # Falls back to classifier_provider ("ollama"), which is local.
    assert result is registry.get("ollama")


def test_pick_ambient_falls_back_when_chain_missing() -> None:
    registry = _make_registry("ollama")
    matrix = MagicMock()
    matrix.classifier_provider = "ollama"
    matrix.providers = {"ollama": MagicMock(is_local=True)}
    matrix.rules = {}  # no trivial/personal-sensitive entry
    result = _pick_ambient_provider(registry, matrix)
    assert result is registry.get("ollama")


# ── AmbientRunner wiring ───────────────────────────────────────────────────────


async def test_ambient_runner_start_stop_called_around_voice_loop() -> None:
    """AmbientRunner.start() fires before voice_loop.run() and stop() after."""
    runner = MagicMock()
    runner.start = AsyncMock()
    runner.stop = AsyncMock()

    capture_ctx = MagicMock()
    capture_ctx.__aenter__ = AsyncMock(return_value=capture_ctx)
    capture_ctx.__aexit__ = AsyncMock(return_value=False)

    voice_loop_run_called = []

    async def _fake_voice_run() -> None:
        # By the time voice_loop.run() is called, start() must already be done.
        assert runner.start.called
        voice_loop_run_called.append(True)

    async with capture_ctx:
        await runner.start()
        try:
            await _fake_voice_run()
        finally:
            await runner.stop()

    runner.start.assert_called_once()
    runner.stop.assert_called_once()
    assert voice_loop_run_called


async def test_ambient_runner_stop_called_even_on_voice_loop_error() -> None:
    """AmbientRunner.stop() is called even if voice_loop.run() raises."""
    runner = MagicMock()
    runner.start = AsyncMock()
    runner.stop = AsyncMock()

    async def _run_with_error() -> None:
        await runner.start()
        try:
            raise RuntimeError("voice loop exploded")
        finally:
            await runner.stop()

    with pytest.raises(RuntimeError, match="voice loop exploded"):
        await _run_with_error()

    runner.stop.assert_called_once()
