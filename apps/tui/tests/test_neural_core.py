"""Unit tests for the NeuralCore orb — pure geometry + state→animation logic.

The async refresh timer and `render()` (which needs a mounted size) are not
driven here; we test `build_orb` directly (what `render` delegates to) and the
`_frame_params` / setters that map voice state to the breathing/speaking pulse.
"""

from __future__ import annotations

import time

import pytest

from jarvis_tui.voice import VoiceState
from jarvis_tui.widgets.neural_core import _STATE_PARAMS, NeuralCore, build_orb


def _plain(lines: list) -> list[str]:
    return [line.plain for line in lines]


# ── build_orb geometry ─────────────────────────────────────────────────


@pytest.mark.parametrize(("w", "h"), [(31, 15), (57, 27), (12, 6), (81, 39)])
def test_grid_dimensions_are_exact(w: int, h: int) -> None:
    lines = build_orb(w, h, phase=0.2, energy=0.0, scale=1.0)
    assert len(lines) == h
    for line in lines:
        assert len(line.plain) == w  # every row padded to full width


def test_nucleus_is_at_the_exact_center() -> None:
    w, h = 57, 27
    lines = build_orb(w, h, phase=0.0, energy=0.0, scale=1.0)
    center_row = lines[h // 2].plain
    assert center_row[w // 2] == "◉"


def test_render_is_deterministic_for_same_inputs() -> None:
    a = build_orb(57, 27, phase=0.3, energy=0.5, scale=1.0)
    b = build_orb(57, 27, phase=0.3, energy=0.5, scale=1.0)
    assert _plain(a) == _plain(b)


def test_speaking_energy_adds_sparkles() -> None:
    def spark_count(energy: float) -> int:
        lines = build_orb(57, 27, phase=0.2, energy=energy, scale=1.0)
        return sum(line.plain.count("✦") + line.plain.count("•") for line in lines)

    assert spark_count(1.0) > spark_count(0.0)


def test_larger_scale_spreads_the_orb_wider() -> None:
    def widest(scale: float) -> int:
        lines = build_orb(81, 39, phase=0.0, energy=0.0, scale=scale)
        return max(len(line.plain.rstrip()) for line in lines)

    # A bigger scale must push the rim out to further columns.
    assert widest(1.0) > widest(0.55)


def test_tiny_grid_does_not_crash() -> None:
    # Defensive: pre-layout / very small terminals must still render cleanly.
    lines = build_orb(12, 6, phase=0.5, energy=1.0, scale=1.2)
    assert len(lines) == 6


# ── NeuralCore state → animation mapping ────────────────────────────────


def test_frame_params_energy_matches_state_table() -> None:
    core = NeuralCore()
    for state, (_period, _amp, energy, _speed) in _STATE_PARAMS.items():
        core.set_voice_state(state)
        phase, e, _scale = core._frame_params()
        assert e == energy
        assert 0.0 <= phase < 1.0


def _scale_range(core: NeuralCore, n: int = 240, span: float = 2.2) -> float:
    base = time.monotonic()
    vals = []
    for i in range(n):
        core._t0 = base - (i / n) * span
        vals.append(core._frame_params()[2])
    return max(vals) - min(vals)


def test_speaking_pulse_is_wider_than_idle_breath() -> None:
    core = NeuralCore()
    core.set_voice_state(VoiceState.OFF)
    idle_range = _scale_range(core)
    core.set_voice_state(VoiceState.SPEAKING)
    speaking_range = _scale_range(core)
    # The speaking grow/shrink must visibly exceed the gentle idle breath.
    assert speaking_range > idle_range
    assert idle_range < 0.12  # idle stays subtle


def test_set_level_clamps_to_unit_range() -> None:
    core = NeuralCore()
    core.set_level(5.0)
    assert core._level == 1.0
    core.set_level(-3.0)
    assert core._level == 0.0
