from __future__ import annotations

import math

from jarvis_terminal.orb import (
    _CORE_HALO_GAP,
    _DOT_ASPECT,
    MOODS,
    BrailleCanvas,
    OrbParams,
    _core_radius,
    _network_nodes,
    _orb_geometry,
    _trace_ring_points,
    blend,
    orb_params,
    render_orb,
)

EMOTIONS = (
    "calm",
    "pleased",
    "amused",
    "focused",
    "curious",
    "concerned",
    "alert",
    "apologetic",
)


def test_braille_canvas_dot_mapping_and_bounds() -> None:
    canvas = BrailleCanvas(2, 2)
    assert len(canvas.rows()) == 2
    assert all(len(row) == 2 for row in canvas.rows())
    assert canvas.rows() == ["\u2800\u2800", "\u2800\u2800"]

    canvas.set(0, 0)
    assert canvas.rows()[0][0] == "\u2801"

    canvas = BrailleCanvas(2, 2)
    canvas.set(1, 3)
    assert canvas.rows()[0][0] == "\u2880"

    canvas = BrailleCanvas(2, 2)
    for x, y in [(-1, 0), (0, -1), (4, 0), (0, 8)]:
        canvas.set(x, y)
    assert canvas.rows() == ["\u2800\u2800", "\u2800\u2800"]


def test_ring_tracing_is_continuous_without_dashes() -> None:
    cx, cy, radius = 27.0, 22.0, 15.0
    points = set(_trace_ring_points(cx, cy, radius, duty=1.0))
    for step in range(721):
        angle = math.tau * step / 720
        target_x = cx + radius * math.cos(angle)
        target_y = cy + radius * math.sin(angle) * _DOT_ASPECT
        assert any(math.hypot(x - target_x, y - target_y) <= 1.0 for x, y in points), (
            f"gap at angle {angle}"
        )


def test_network_fills_inner_ring_and_stays_outside_halo() -> None:
    params = MOODS["calm"]
    cx, cy, radii = _orb_geometry(42, 22)
    inner_radius = radii[2]
    nodes = _network_nodes(cx, cy, inner_radius, params.scale)
    assert len(nodes) == 24

    distances = [math.hypot(x - cx, (y - cy) / _DOT_ASPECT) for x, y in nodes]
    assert max(distances) > 0.7 * inner_radius
    assert inner_radius - max(distances) >= 3.0 - 1e-6
    assert min(distances) >= 0.25 * (inner_radius - 3.0)

    max_halo_radius = (
        max(_core_radius(params, params.pulse * fraction) for fraction in (0.0, 0.25, 0.5, 0.75))
        + _CORE_HALO_GAP
    )
    assert min(distances) >= max_halo_radius + 2.0 - 1e-6

    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            assert (
                math.hypot(
                    nodes[i][0] - nodes[j][0],
                    nodes[i][1] - nodes[j][1],
                )
                >= 4.0
            )


def test_all_moods_are_defined() -> None:
    assert set(MOODS) == set(EMOTIONS)


def test_orb_params_for_every_emotion_and_fallbacks() -> None:
    for emotion in EMOTIONS:
        assert orb_params(emotion, "idle") == MOODS[emotion]
    assert orb_params(None, "idle") == MOODS["calm"]
    assert orb_params("unknown", "idle") == MOODS["calm"]

    for state in ("thinking", "working"):
        base = MOODS["calm"]
        params = orb_params("calm", state)
        assert params.ring_periods == tuple(period / 3 for period in base.ring_periods)
        assert params.net == 1.0
        assert params.pulse == min(base.pulse, 0.9)

    confirm = orb_params("calm", "confirm")
    assert confirm.outer == "#FFB547"
    assert math.isinf(confirm.ring_periods[1])

    disconnected = orb_params("alert", "idle", connected=False)
    assert disconnected.accent == "#334454"
    assert disconnected.outer == "#334454"
    assert all(math.isinf(period) for period in disconnected.ring_periods)
    assert disconnected.net == 0.1
    assert disconnected.pulse == 6.0


def test_blend_endpoints_clamping_and_colour_midpoint() -> None:
    a = MOODS["calm"]
    b = MOODS["alert"]
    assert blend(a, b, 0.0) == a
    assert blend(a, b, 1.0) == b
    assert blend(a, b, -2.0) == a
    assert blend(a, b, 3.0) == b

    black = OrbParams("#000000", "#000000", (1.0, 1.0, 1.0), 1.0, 0.5, 1.0)
    white = OrbParams("#FFFFFF", "#FFFFFF", (2.0, 2.0, 2.0), 2.0, 0.5, 1.0)
    grey = blend(black, white, 0.5)
    assert grey.accent.upper() in ("#7F7F7F", "#808080")
    assert grey.outer.upper() in ("#7F7F7F", "#808080")
    assert grey.ring_periods == (1.5, 1.5, 1.5)


def test_blend_infinite_ring_period_rule() -> None:
    finite = MOODS["calm"]
    infinite = orb_params("calm", "confirm")
    early = blend(finite, infinite, 0.25)
    late = blend(finite, infinite, 0.75)
    assert early.ring_periods[1] == finite.ring_periods[1]
    assert math.isinf(late.ring_periods[1])


def test_render_orb_is_braille_only_deterministic_and_animated() -> None:
    params = orb_params("calm", "idle")
    first = render_orb(params, 0.0, 24, 10)
    second = render_orb(params, 0.0, 24, 10)
    assert first == second
    assert len(first) == 10
    assert all(len(row) == 24 for row in first)

    for row in first:
        for char, color in row:
            assert len(char) == 1
            assert 0x2800 <= ord(char) <= 0x28FF
            assert not char.isalpha()
            assert not char.isdigit()
            assert color.startswith("#")
            assert len(color) == 7

    later = render_orb(params, 1.5, 24, 10)
    assert later != first

    blank = render_orb(params, 0.0, 11, 5)
    assert len(blank) == 5
    assert all(len(row) == 11 for row in blank)
    assert all(char == "\u2800" and color == "#05070d" for row in blank for char, color in row)
