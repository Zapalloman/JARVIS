"""NeuralCore — the animated 'brain' orb that is Jarvis's physical presence.

A circular neural sphere (concentric rings + radial filaments + organic
clusters + twinkling synapses + a bright nucleus) rendered in cyan shades.
It is always on screen and always moving, so the AI feels alive:

    idle      → breathes very slowly (gentle scale + brightness pulse)
    listening → same breath, a touch brighter
    processing→ quicker rotation, mid brightness
    speaking  → grows/shrinks in a speech-like rhythm, bright, more sparkles

The rhythm while speaking is synthetic for now; `set_level()` lets a future
host-client feed real TTS amplitude so the pulse syncs to the actual audio.

`build_orb` is a pure function (no Textual, no asyncio) so the geometry and
brightness response are unit-tested directly.
"""

from __future__ import annotations

import math
import time
from typing import Any

from rich.text import Text
from textual.widget import Widget

from jarvis_tui.voice import VoiceState

# Dim → bright cyan ramp. Index 0 is nearly background; last is hot white-cyan.
SHADES = [
    "#0a2730",
    "#0d3b4a",
    "#15576b",
    "#1c7a94",
    "#2b9cbd",
    "#4fc3f7",
    "#82e9ff",
    "#c7f5ff",
]

# Char-cell aspect (height / width) — multiply the x-radius by this so a
# logical circle renders visually round in a terminal.
ASPECT = 2.05


def _prng(seed: float) -> float:
    """Cheap deterministic pseudo-random in [0,1) from a float seed."""
    x = math.sin(seed * 12.9898) * 43758.5453
    return x - math.floor(x)


def _filament_glyph(th: float) -> str:
    """Line glyph for a radial spoke at screen-angle ``th`` (row axis = +down)."""
    dx = ASPECT * math.cos(th)
    dy = math.sin(th)
    if abs(dy) < 0.35 * abs(dx):
        return "─"
    if abs(dx) < 0.35 * abs(dy):
        return "│"
    return "╲" if (dy / dx) > 0 else "╱"


def build_orb(w: int, h: int, *, phase: float, energy: float, scale: float) -> list[Text]:
    """Render one frame of the orb as ``h`` Rich ``Text`` rows of width ``w``.

    ``phase`` advances continuously (rotation / sparkle drift / pulse / breath),
    ``energy`` in [0,1] is speaking intensity (brightness + sparkle count),
    ``scale`` in ~[0.8,1.2] is the breathing/speaking size multiplier.
    """
    cx, cy = w // 2, h // 2
    base_maxr = min((h / 2) - 1.0, (w / ASPECT / 2) - 1.0)
    maxr = max(2.0, base_maxr * scale)
    cells: dict[tuple[int, int], tuple[str, float]] = {}

    def put(row: int, col: int, char: str, base: float) -> None:
        if 0 <= row < h and 0 <= col < w:
            prev = cells.get((row, col))
            if prev is None or base >= prev[1]:
                cells[(row, col)] = (char, base)

    def plot(rr: float, th: float, char: str, base: float) -> None:
        put(cy + round(rr * math.sin(th)), cx + round(ASPECT * rr * math.cos(th)), char, base)

    rot = 2 * math.pi * phase * 0.10

    # 1. Concentric rings — dense dotted arcs; the outermost is the rim.
    n_rings = max(4, int(maxr / 1.7))
    for ri in range(1, n_rings + 1):
        r = maxr * ri / n_rings
        rim = ri == n_rings
        step = 4 if rim else 6
        for deg in range(0, 360, step):
            th = math.radians(deg) + (rot * 0.3 if rim else 0.0)
            if rim and _prng(deg + ri) < 0.30:
                continue  # gap → organic edge
            plot(r, th, "∘" if rim else "·", 0.62 if rim else 0.30 + 0.10 * (ri / n_rings))

    # 2. Radial filaments — continuous lines, organic varied length + gaps.
    n_spokes = 28
    for k in range(n_spokes):
        th = rot + k * (2 * math.pi / n_spokes)
        glyph = _filament_glyph(th)
        length = (0.55 + 0.45 * _prng(k * 3.1)) * maxr
        rr = 1.4
        while rr < length:
            if _prng(k + rr) > 0.22:
                plot(rr, th, glyph, 0.26 + 0.30 * (rr / maxr))
            rr += 0.9

    # 3. Organic hot clusters — bright knots drifting with the rotation.
    for c in range(7):
        base_th = 2 * math.pi * _prng(c * 7.7) + rot * 1.6
        base_r = (0.30 + 0.55 * _prng(c * 2.3)) * maxr
        size = 2 + int(3 * _prng(c * 5.1))
        for s in range(size):
            th = base_th + (_prng(c * 9.0 + s) - 0.5) * 0.6
            rr = base_r + (_prng(c * 4.0 + s) - 0.5) * 1.8
            plot(rr, th, "✦" if s == 0 else "•", 0.78 + 0.20 * energy)

    # 4. Core swirl + bright nucleus.
    for t in range(22):
        rr = 0.4 + t * 0.16
        if rr > maxr * 0.42:
            break
        plot(rr, t * 0.5 + rot * 3.0, "·", 0.55)
    put(cy, cx, "◉", 1.0)
    put(cy, cx - 1, "(", 0.9)
    put(cy, cx + 1, ")", 0.9)
    put(cy - 1, cx, "╵", 0.7)
    put(cy + 1, cx, "╷", 0.7)

    # 5. Twinkling synapses drifting every frame (constant motion).
    n_spark = 10 + int(24 * energy)
    for i in range(n_spark):
        a = (phase * 2.2 + i * 0.61803) % 1.0
        rr = 1.2 + (maxr - 1.2) * ((i * 0.37 + phase * 1.3) % 1.0)
        plot(rr, 2 * math.pi * a, "✦" if (i % 4 == 0) else "•", 0.92)

    # Compose with a slow brightness breath + an expanding pulse ring.
    breath = 0.5 + 0.5 * math.sin(2 * math.pi * phase)
    pulse_r = (phase % 1.0) * maxr
    lines: list[Text] = []
    for row in range(h):
        line = Text()
        for col in range(w):
            cell = cells.get((row, col))
            if cell is None:
                line.append(" ")
                continue
            char, base = cell
            dr = math.hypot((col - cx) / ASPECT, row - cy)
            pulse = max(0.0, 1.0 - abs(dr - pulse_r) / 1.4) * (0.20 + 0.65 * energy)
            # Energy lifts the whole orb's brightness so idle / thinking /
            # speaking read as clearly different glow levels, not just motion.
            amp = 0.34 + 0.30 * breath + 0.36 * energy
            bright = min(1.0, base * amp + pulse)
            idx = max(0, min(len(SHADES) - 1, round(bright * (len(SHADES) - 1))))
            line.append(char, style=SHADES[idx])
        lines.append(line)
    return lines


# Per-state animation tuning: (breath_period_s, breath_amp, energy, phase_speed).
# The states must look obviously different:
#   off       → slow, dim, barely moving (resting breath)
#   listening → a touch brighter, attentive
#   processing→ NO size pulse but fast rotation + bright (visibly "thinking")
#   speaking  → big grow/shrink + brightest (visibly "talking")
_STATE_PARAMS: dict[str, tuple[float, float, float, float]] = {
    VoiceState.OFF: (6.0, 0.03, 0.0, 0.10),
    VoiceState.LISTENING: (4.5, 0.05, 0.20, 0.16),
    VoiceState.CAPTURING: (3.0, 0.08, 0.32, 0.24),
    VoiceState.PROCESSING: (1.2, 0.05, 0.62, 0.48),
    VoiceState.SPEAKING: (0.5, 0.16, 1.0, 0.22),
}


class NeuralCore(Widget):
    """Always-on animated orb that embodies Jarvis's current state."""

    DEFAULT_CSS = """
    NeuralCore {
        width: 1fr;
        height: 1fr;
        content-align: center middle;
        background: #0a0e14;
        color: #4fc3f7;
    }
    """

    # ~12 fps: smooth enough to read as constant motion, light on CPU.
    _FPS = 12.0

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._state: VoiceState = VoiceState.OFF
        self._t0 = time.monotonic()
        self._level: float = 0.0  # external TTS amplitude hook (0..1)

    def on_mount(self) -> None:
        self.set_interval(1.0 / self._FPS, self.refresh)

    def set_voice_state(self, state: VoiceState) -> None:
        self._state = state

    def set_level(self, level: float) -> None:
        """Feed real TTS amplitude (0..1) so the speaking pulse syncs to audio."""
        self._level = max(0.0, min(1.0, level))

    def _frame_params(self) -> tuple[float, float, float]:
        """Resolve (phase, energy, scale) for the current instant + state."""
        t = time.monotonic() - self._t0
        period, amp, energy, speed = _STATE_PARAMS.get(self._state, _STATE_PARAMS[VoiceState.OFF])
        phase = (t * speed) % 1.0
        wave = math.sin(2 * math.pi * t / period)
        if self._state == VoiceState.SPEAKING:
            # Bias toward real audio level when available; otherwise the rhythm.
            drive = max(self._level, 0.5 + 0.5 * wave)
            scale = 1.0 + amp * (2 * drive - 1.0)
        else:
            scale = 1.0 + amp * wave
        return phase, energy, scale

    def render(self) -> Text:
        w, h = self.size.width, self.size.height
        if w < 12 or h < 6:
            return Text("")
        phase, energy, scale = self._frame_params()
        lines = build_orb(w, h, phase=phase, energy=energy, scale=scale)
        out = Text()
        for i, line in enumerate(lines):
            if i:
                out.append("\n")
            out.append_text(line)
        return out
