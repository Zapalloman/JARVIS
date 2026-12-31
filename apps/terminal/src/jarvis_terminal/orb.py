"""Pure, deterministic braille orb renderer for the Jarvis terminal.

This module intentionally has no Textual dependency: it turns a mood/state
configuration and a timestamp into rows of coloured braille cells.
"""

from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass, replace

BACKGROUND = "#05070d"
BLANK = "\u2800"

# Braille dot bit for (dot_x, dot_y) inside a 2x4 cell.
_DOT_BITS: tuple[tuple[int, int, int, int], tuple[int, int, int, int]] = (
    (0x01, 0x02, 0x04, 0x40),
    (0x08, 0x10, 0x20, 0x80),
)


class BrailleCanvas:
    """A grid of 2x4-dot braille cells."""

    def __init__(self, width_cells: int, height_cells: int) -> None:
        self.width_cells = width_cells
        self.height_cells = height_cells
        self._cells: list[list[int]] = [
            [0] * max(0, width_cells) for _ in range(max(0, height_cells))
        ]

    def set(self, x: int, y: int) -> None:
        """Light the dot at (x, y); out-of-range dots are ignored."""
        if x < 0 or y < 0 or x >= self.width_cells * 2 or y >= self.height_cells * 4:
            return
        cell_x, dot_x = divmod(x, 2)
        cell_y, dot_y = divmod(y, 4)
        self._cells[cell_y][cell_x] |= _DOT_BITS[dot_x][dot_y]

    def rows(self) -> list[str]:
        """Return exactly ``height_cells`` strings of ``width_cells`` chars."""
        rows: list[str] = []
        for cell_row in self._cells:
            rows.append("".join(chr(0x2800 + bits) for bits in cell_row))
        return rows


@dataclass(frozen=True)
class OrbParams:
    accent: str
    outer: str
    ring_periods: tuple[float, float, float]
    pulse: float
    net: float
    scale: float


MOODS: dict[str, OrbParams] = {
    "calm": OrbParams("#4FD1FF", "#4FD1FF", (48.0, 70.0, 36.0), 5.0, 0.35, 1.04),
    "pleased": OrbParams("#7FE3FF", "#7FE3FF", (34.0, 50.0, 26.0), 3.4, 0.6, 1.09),
    "amused": OrbParams("#B8F2FF", "#7FE3FF", (22.0, 58.0, 16.0), 1.3, 0.55, 1.06),
    "focused": OrbParams("#2EC5FF", "#2EC5FF", (14.0, 18.0, 10.0), 1.0, 0.9, 1.03),
    "curious": OrbParams("#4FF0E0", "#4FD1FF", (28.0, 40.0, 22.0), 2.2, 0.7, 1.07),
    "concerned": OrbParams("#5C9DB8", "#5C9DB8", (60.0, 85.0, 50.0), 2.8, 0.3, 1.02),
    "alert": OrbParams("#4FD1FF", "#FFB547", (10.0, 13.0, 8.0), 0.8, 1.0, 1.05),
    "apologetic": OrbParams("#7A9BAD", "#7A9BAD", (75.0, 100.0, 64.0), 6.0, 0.2, 1.02),
}


def orb_params(emotion: str | None, state: str, *, connected: bool = True) -> OrbParams:
    """Resolve the orb parameters for an emotion and terminal state."""
    base = MOODS.get(emotion or "", MOODS["calm"])
    params = base

    if state in ("thinking", "working"):
        periods = (
            base.ring_periods[0] / 3.0,
            base.ring_periods[1] / 3.0,
            base.ring_periods[2] / 3.0,
        )
        params = replace(
            base,
            ring_periods=periods,
            pulse=min(base.pulse, 0.9),
            net=1.0,
        )
    elif state == "confirm":
        params = replace(
            base,
            outer="#FFB547",
            ring_periods=(base.ring_periods[0], math.inf, base.ring_periods[2]),
        )

    if not connected:
        params = replace(
            params,
            accent="#334454",
            outer="#334454",
            ring_periods=(math.inf, math.inf, math.inf),
            pulse=6.0,
            net=0.1,
        )
    return params


def _parse_hex(value: str) -> tuple[int, int, int]:
    raw = value.lstrip("#")
    return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)


def _format_hex(red: int, green: int, blue: int) -> str:
    return f"#{red:02X}{green:02X}{blue:02X}"


def _blend_color(a: str, b: str, k: float) -> str:
    ar, ag, ab = _parse_hex(a)
    br, bg, bb = _parse_hex(b)
    return _format_hex(
        round(ar + (br - ar) * k),
        round(ag + (bg - ag) * k),
        round(ab + (bb - ab) * k),
    )


def _blend_period(a: float, b: float, k: float) -> float:
    if a == b:
        return a
    if math.isinf(a) or math.isinf(b):
        if k >= 0.5:
            return math.inf
        return b if math.isinf(a) else a
    return a + (b - a) * k


def _blend_number(a: float, b: float, k: float) -> float:
    return a + (b - a) * k


def blend(a: OrbParams, b: OrbParams, k: float) -> OrbParams:
    """Interpolate linearly between two orb configurations."""
    k = max(0.0, min(1.0, k))
    if k == 0.0:
        return a
    if k == 1.0:
        return b
    return OrbParams(
        accent=_blend_color(a.accent, b.accent, k),
        outer=_blend_color(a.outer, b.outer, k),
        ring_periods=(
            _blend_period(a.ring_periods[0], b.ring_periods[0], k),
            _blend_period(a.ring_periods[1], b.ring_periods[1], k),
            _blend_period(a.ring_periods[2], b.ring_periods[2], k),
        ),
        pulse=_blend_number(a.pulse, b.pulse, k),
        net=_blend_number(a.net, b.net, k),
        scale=_blend_number(a.scale, b.scale, k),
    )


# Braille cells are 2 dots wide and 4 dots tall. In a terminal cell (roughly
# twice as tall as wide) the dot grid is already square, so the vertical dot
# aspect correction is 1.0.
_DOT_ASPECT = 1.0
_RING_SAMPLES_PER_DOT = 6.0
_CORE_BASE_RADIUS = 3.5
_CORE_BREATH = 1.0
_CORE_HALO_GAP = 2.0
_MIN_NODE_SEPARATION = 4.0


def _plot(
    canvas: BrailleCanvas,
    colors: dict[tuple[int, int], str],
    x: int,
    y: int,
    color: str,
) -> None:
    if x < 0 or y < 0 or x >= canvas.width_cells * 2 or y >= canvas.height_cells * 4:
        return
    canvas.set(x, y)
    colors[(x // 2, y // 4)] = color


def _bresenham(x0: int, y0: int, x1: int, y1: int) -> list[tuple[int, int]]:
    points: list[tuple[int, int]] = []
    dx = abs(x1 - x0)
    sx = 1 if x0 < x1 else -1
    dy = -abs(y1 - y0)
    sy = 1 if y0 < y1 else -1
    error = dx + dy
    x, y = x0, y0
    while True:
        points.append((x, y))
        if x == x1 and y == y1:
            break
        doubled = 2 * error
        if doubled >= dy:
            error += dy
            x += sx
        if doubled <= dx:
            error += dx
            y += sy
    return points


def _network_nodes(
    cx: float,
    cy: float,
    inner_radius: float,
    scale: float,
) -> list[tuple[int, int]]:
    """Place 24 nodes in two staggered rings, filling the inner ring."""
    network_radius = max(0.5, inner_radius - 3.0)
    max_core_radius = _CORE_BASE_RADIUS * scale + _CORE_BREATH
    min_required = max_core_radius + _CORE_HALO_GAP + 2.0
    lower = max(0.25 * network_radius, min_required + 0.75)
    upper = max(0.0, network_radius - 0.75)
    if lower >= upper:
        lower = max(0.0, min(lower, upper * 0.6))
        upper = max(lower, upper)

    rng = random.Random(7)
    points: list[list[float]] = []
    for circle_index, fraction in enumerate((0.52, 0.98)):
        base_radius = min(upper, max(lower, fraction * network_radius))
        angle_offset = 0.0 if circle_index == 0 else math.pi / 12.0
        for index in range(12):
            angle = math.tau * index / 12.0 + angle_offset
            jitter = 1.0 + rng.uniform(-0.15, 0.15)
            radius = min(upper, max(lower, base_radius * jitter))
            points.append(
                [
                    cx + radius * math.cos(angle),
                    cy + radius * math.sin(angle) * _DOT_ASPECT,
                ]
            )

    def clamp_to_annulus() -> None:
        for point in points:
            dx = point[0] - cx
            dy = point[1] - cy
            radius = math.hypot(dx, dy)
            if radius <= 0:
                continue
            target = min(upper, max(lower, radius))
            factor = target / radius
            point[0] = cx + dx * factor
            point[1] = cy + dy * factor

    # Spread overlaps while keeping every centre inside the allowed annulus.
    for _ in range(80):
        moved = False
        for i in range(len(points)):
            for j in range(i + 1, len(points)):
                dx = points[j][0] - points[i][0]
                dy = points[j][1] - points[i][1]
                distance = math.hypot(dx, dy)
                if distance >= _MIN_NODE_SEPARATION + 0.4:
                    continue
                if distance < 1e-6:
                    angle = math.tau * ((i * 7 + j * 13) % len(points)) / len(points)
                    ux, uy = math.cos(angle), math.sin(angle)
                else:
                    ux, uy = dx / distance, dy / distance
                push = (_MIN_NODE_SEPARATION + 0.4 - distance) / 2.0
                points[i][0] -= ux * push
                points[i][1] -= uy * push
                points[j][0] += ux * push
                points[j][1] += uy * push
                moved = True
        clamp_to_annulus()
        if not moved:
            break

    # Rounding can shave the gap slightly; verify on integer centres.
    for _ in range(80):
        rounded = [(round(point[0]), round(point[1])) for point in points]
        had_overlap = False
        for i in range(len(rounded)):
            for j in range(i + 1, len(rounded)):
                dx = rounded[j][0] - rounded[i][0]
                dy = rounded[j][1] - rounded[i][1]
                distance = math.hypot(dx, dy)
                if distance >= _MIN_NODE_SEPARATION:
                    continue
                had_overlap = True
                fdx = points[j][0] - points[i][0]
                fdy = points[j][1] - points[i][1]
                fdistance = math.hypot(fdx, fdy)
                if fdistance < 1e-6:
                    angle = math.tau * ((i * 5 + j * 11) % len(points)) / len(points)
                    ux, uy = math.cos(angle), math.sin(angle)
                else:
                    ux, uy = fdx / fdistance, fdy / fdistance
                push = (_MIN_NODE_SEPARATION - distance) / 2.0 + 0.3
                points[i][0] -= ux * push
                points[i][1] -= uy * push
                points[j][0] += ux * push
                points[j][1] += uy * push
        clamp_to_annulus()
        if not had_overlap:
            break

    return [(round(point[0]), round(point[1])) for point in points]


def _network_edges(nodes: list[tuple[int, int]]) -> list[tuple[int, int]]:
    edge_set: set[tuple[int, int]] = set()
    for i, (xi, yi) in enumerate(nodes):
        distances = sorted(
            (
                math.hypot(xi - xj, yi - yj),
                j,
            )
            for j, (xj, yj) in enumerate(nodes)
            if i != j
        )
        # Alternate between two and three nearest neighbours per node.
        for _, j in distances[: 2 + (i % 2)]:
            edge_set.add((min(i, j), max(i, j)))
    return sorted(edge_set)


def _spoke_nodes(
    nodes: list[tuple[int, int]],
    cx: float,
    cy: float,
) -> list[int]:
    """Pick the four nodes closest to the cardinal directions for spokes."""
    chosen: list[int] = []
    targets = (0.0, math.pi / 2.0, math.pi, 3.0 * math.pi / 2.0)
    for target in targets:
        best_index = -1
        best_difference = math.inf
        for index, (x, y) in enumerate(nodes):
            if index in chosen:
                continue
            angle = math.atan2((y - cy) / _DOT_ASPECT, x - cx)
            difference = abs((angle - target + math.pi) % math.tau - math.pi)
            if difference < best_difference:
                best_difference = difference
                best_index = index
        if best_index >= 0:
            chosen.append(best_index)
    return chosen


def _trace_ring_points(
    cx: float,
    cy: float,
    radius: float,
    *,
    aspect: float = _DOT_ASPECT,
    dashes: int = 1,
    duty: float = 1.0,
    phase: float = 0.0,
) -> list[tuple[int, int]]:
    """Trace a ring by angle, with at least four samples per dot length."""
    if radius <= 0:
        return []
    circumference = math.tau * max(radius, radius * abs(aspect))
    samples = max(64, math.ceil(circumference * _RING_SAMPLES_PER_DOT))
    points: list[tuple[int, int]] = []
    for index in range(samples):
        angle = math.tau * index / samples
        if duty < 1.0:
            fraction = (angle / math.tau - phase) % 1.0
            dash_position = (fraction * max(1, dashes)) % 1.0
            if dash_position >= duty:
                continue
        x = round(cx + radius * math.cos(angle))
        y = round(cy + radius * math.sin(angle) * aspect)
        points.append((x, y))
    return points


def _draw_ring(
    canvas: BrailleCanvas,
    colors: dict[tuple[int, int], str],
    cx: float,
    cy: float,
    radius: float,
    color: str,
    period: float,
    time_s: float,
    dashes: int,
    duty: float,
) -> None:
    phase = time_s / period if math.isfinite(period) and period > 0 else 0.0
    for x, y in _trace_ring_points(
        cx,
        cy,
        radius,
        dashes=dashes,
        duty=duty,
        phase=phase,
    ):
        _plot(canvas, colors, x, y, color)


def _ring_radii(outer_radius: float) -> tuple[float, float, float]:
    gap = max(4.5, outer_radius * 0.22)
    gap = min(gap, max(1.0, (outer_radius - 2.0) / 2.0))
    return outer_radius, outer_radius - gap, outer_radius - 2.0 * gap


def _orb_geometry(
    width_cells: int,
    height_cells: int,
) -> tuple[float, float, tuple[float, float, float]]:
    dot_width = width_cells * 2
    dot_height = height_cells * 4
    cx = (dot_width - 1) / 2.0
    cy = (dot_height - 1) / 2.0
    outer_radius = min(dot_width, dot_height) * 0.45
    return cx, cy, _ring_radii(outer_radius)


def _core_radius(params: OrbParams, time_s: float) -> float:
    breath = (
        math.sin(math.tau * time_s / params.pulse)
        if math.isfinite(params.pulse) and params.pulse > 0
        else 0.0
    )
    return max(1.0, _CORE_BASE_RADIUS * params.scale + _CORE_BREATH * breath)


def _draw_core(
    canvas: BrailleCanvas,
    colors: dict[tuple[int, int], str],
    cx: float,
    cy: float,
    params: OrbParams,
    core_radius: float,
) -> None:
    halo_radius = core_radius + _CORE_HALO_GAP

    min_x = max(0, math.floor(cx - core_radius))
    max_x = min(canvas.width_cells * 2 - 1, math.ceil(cx + core_radius))
    min_y = max(0, math.floor(cy - core_radius * _DOT_ASPECT))
    max_y = min(
        canvas.height_cells * 4 - 1,
        math.ceil(cy + core_radius * _DOT_ASPECT),
    )
    for y in range(min_y, max_y + 1):
        for x in range(min_x, max_x + 1):
            if math.hypot(x - cx, (y - cy) / _DOT_ASPECT) <= core_radius:
                _plot(canvas, colors, x, y, params.accent)

    for x, y in _trace_ring_points(cx, cy, halo_radius, duty=1.0):
        _plot(canvas, colors, x, y, params.accent)


def render_orb(
    params: OrbParams,
    t: float,
    width_cells: int,
    height_cells: int,
) -> list[list[tuple[str, str]]]:
    """Render the orb into rows of ``(braille char, colour)`` cells."""
    if width_cells < 12 or height_cells < 6:
        return [
            [(BLANK, BACKGROUND) for _ in range(max(0, width_cells))]
            for _ in range(max(0, height_cells))
        ]

    canvas = BrailleCanvas(width_cells, height_cells)
    colors: dict[tuple[int, int], str] = {}

    cx, cy, ring_radii = _orb_geometry(width_cells, height_cells)
    inner_radius = ring_radii[2]
    core_radius = _core_radius(params, t)
    halo_radius = core_radius + _CORE_HALO_GAP

    # 1. Neural network inside the inner ring (lowest colour priority).
    node_positions = _network_nodes(cx, cy, inner_radius, params.scale)
    edges = _network_edges(node_positions)
    frame = math.floor(t * 4)

    def edge_is_lit(index: int) -> bool:
        digest = hashlib.sha256(f"{index}:{frame}".encode()).digest()
        ratio = int.from_bytes(digest[:4], "big") / 0x100000000
        return ratio < params.net

    for edge_index, (i, j) in enumerate(edges):
        if not edge_is_lit(edge_index):
            continue
        x0, y0 = node_positions[i]
        x1, y1 = node_positions[j]
        for x, y in _bresenham(x0, y0, x1, y1):
            _plot(canvas, colors, x, y, params.accent)

    for spoke_index, node_index in enumerate(_spoke_nodes(node_positions, cx, cy)):
        if not edge_is_lit(len(edges) + spoke_index):
            continue
        nx, ny = node_positions[node_index]
        angle = math.atan2((ny - cy) / _DOT_ASPECT, nx - cx)
        sx = round(cx + halo_radius * math.cos(angle))
        sy = round(cy + halo_radius * math.sin(angle) * _DOT_ASPECT)
        for x, y in _bresenham(sx, sy, nx, ny):
            _plot(canvas, colors, x, y, params.accent)

    for x, y in node_positions:
        for dx in (0, 1):
            for dy in (0, 1):
                _plot(canvas, colors, x + dx, y + dy, params.accent)

    # 2. Three concentric dashed rings (over the network).
    ring_specs = (
        (ring_radii[0], params.outer, params.ring_periods[0], 12, 0.70),
        (ring_radii[1], params.accent, params.ring_periods[1], 3, 0.80),
        (ring_radii[2], params.accent, params.ring_periods[2], 1, 0.85),
    )
    for radius, color, period, dashes, duty in ring_specs:
        _draw_ring(canvas, colors, cx, cy, radius, color, period, t, dashes, duty)

    # 3. Core disc and halo (highest colour priority).
    _draw_core(canvas, colors, cx, cy, params, core_radius)

    braille_rows = canvas.rows()
    result: list[list[tuple[str, str]]] = []
    for cell_y, braille_row in enumerate(braille_rows):
        row: list[tuple[str, str]] = []
        for cell_x, char in enumerate(braille_row):
            row.append((char, colors.get((cell_x, cell_y), BACKGROUND)))
        result.append(row)
    return result
