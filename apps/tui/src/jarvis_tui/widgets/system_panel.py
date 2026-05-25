"""SystemPanel — right-docked HUD telemetry panel.

Renders live system state alongside the conversation so the screen has the
multi-panel "Stark HUD" feel without simulating fake data. Sections:

    ✦ SISTEMA     provider, model, voz, tokens, sesión
    ✦ RUTEO       last classification + active mode
    ✦ HERRAMIENTAS  registered local tool names

The panel exposes setters (`set_provider`, `set_voice_state`, `set_turn`,
…) so the app wires real values in as they change. No business logic
lives here — just rendering.
"""

from __future__ import annotations

from collections import deque
from typing import Any

from textual.widgets import Static

from jarvis_tui.voice import VoiceState

# Sparkline ramp + how many recent turns to plot.
_SPARK = "▁▂▃▄▅▆▇█"
_HISTORY = 14

# Rough blended USD price per 1k tokens, matched by substring of the model
# slug. Groq's free tier is ~0; cloud fallbacks are approximate and meant for
# visibility, not billing. Edit as provider pricing changes.
_PRICES_PER_1K: dict[str, float] = {
    "scout": 0.0,
    "llama": 0.0,  # Groq free tier
    "deepseek": 0.0004,
    "kimi": 0.0009,
    "moonshot": 0.0009,
    "gpt": 0.005,
    "claude": 0.006,
}


def _price_per_1k(model: str) -> float:
    """Look up the blended price per 1k tokens by model-slug substring."""
    m = model.lower()
    for key, price in _PRICES_PER_1K.items():
        if key in m:
            return price
    return 0.0


# Per voice state: pre-rendered Textual markup for the right-panel readout.
# The header VoiceIndicator already animates a fuller waveform; here we just
# want a compact identifier the eye can park on.
_VOICE_LABELS: dict[str, str] = {
    VoiceState.OFF: "[#455a64]◌ apagado[/#455a64]",
    VoiceState.LISTENING: "[#81c784]◎ escucha[/#81c784]",
    VoiceState.CAPTURING: "[#ffd54f bold]● captura[/#ffd54f bold]",
    VoiceState.PROCESSING: "[#4fc3f7]◐ procesa[/#4fc3f7]",
    VoiceState.SPEAKING: "[#82b1ff bold]♪ habla[/#82b1ff bold]",
}


class SystemPanel(Static):
    """Live HUD panel docked on the right side of the screen."""

    DEFAULT_CSS = """
    SystemPanel {
        dock: right;
        width: 34;
        background: #0a0e14;
        padding: 1 2;
        border-left: vkey #1c2833;
        color: #b0bec5;
    }
    """

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._provider: str = "—"
        self._model: str = "—"
        self._voice_state: VoiceState = VoiceState.OFF
        self._tools: list[str] = []
        self._classification: str = "—"
        self._mode: str = "—"
        self._tokens: int | None = None
        self._session_id: str = "—"
        self._token_history: deque[int] = deque(maxlen=_HISTORY)
        self._cost_usd: float = 0.0

    def on_mount(self) -> None:
        # Periodic re-render so voice state animations stay current even when
        # the orchestrator hasn't pushed an explicit update.
        self.update(self._compose_panel())
        self.set_interval(0.4, self._refresh)

    def _refresh(self) -> None:
        self.update(self._compose_panel())

    # ── setters (called from app.py) ──────────────────────────────────

    def set_provider(self, name: str, model: str = "—") -> None:
        self._provider = name
        # Models often have long slug names (llama-4-scout-17b-16e-instruct).
        # Truncate so the panel doesn't blow up its 34-col width.
        self._model = model if len(model) <= 24 else model[:23] + "…"
        self._refresh()

    def set_voice_state(self, state: VoiceState) -> None:
        self._voice_state = state
        # Don't refresh here — the timer picks it up to avoid render bursts.

    def set_tools(self, names: list[str]) -> None:
        self._tools = list(names)
        self._refresh()

    def set_turn(
        self,
        *,
        classification: str,
        mode: str,
        tokens: int | None,
    ) -> None:
        self._classification = classification or "—"
        self._mode = mode or "—"
        self._tokens = tokens
        if tokens:
            self._token_history.append(tokens)
            self._cost_usd += tokens / 1000.0 * _price_per_1k(self._model)
        self._refresh()

    def set_session(self, session_id: str | None) -> None:
        self._session_id = (session_id or "—")[:8]
        self._refresh()

    # ── rendering ─────────────────────────────────────────────────────

    def _compose_panel(self) -> str:
        return self._format_panel(
            provider=self._provider,
            model=self._model,
            voice=self._voice_state,
            tools=self._tools,
            classification=self._classification,
            mode=self._mode,
            tokens=self._tokens,
            session_id=self._session_id,
            token_history=list(self._token_history),
            cost_usd=self._cost_usd,
        )

    @staticmethod
    def _sparkline(values: list[int]) -> str:
        """Render recent token counts as a unicode block sparkline."""
        if not values:
            return ""
        hi = max(values) or 1
        return "".join(
            _SPARK[min(len(_SPARK) - 1, round(v / hi * (len(_SPARK) - 1)))] for v in values
        )

    @staticmethod
    def _format_panel(
        *,
        provider: str,
        model: str,
        voice: VoiceState,
        tools: list[str],
        classification: str,
        mode: str,
        tokens: int | None,
        session_id: str,
        token_history: list[int],
        cost_usd: float,
    ) -> str:
        """Pure function: render the full panel markup.

        Extracted so the per-section composition can be unit-tested without
        mounting a Textual app. All inputs are plain values.
        """
        voice_label = _VOICE_LABELS.get(voice, "—")
        tokens_str = f"{tokens}" if tokens else "—"
        spark = SystemPanel._sparkline(token_history)
        # Sub-cent spend prints more decimals so it never collapses to $0.00.
        cost_str = f"${cost_usd:.4f}" if cost_usd < 0.01 else f"${cost_usd:.2f}"

        def label(name: str, value: str) -> str:
            return f"[#546e7a]{name:<9}[/#546e7a][#eceff1]{value}[/#eceff1]"

        def section(title: str) -> list[str]:
            return [
                f"[bold #4fc3f7]✦ {title}[/bold #4fc3f7]",
                "[#1c2833]──────────────────────────────[/#1c2833]",
            ]

        lines: list[str] = []
        lines.extend(section("SISTEMA"))
        lines.append(label("provider", provider))
        lines.append(label("model", model))
        lines.append(f"[#546e7a]{'voz':<9}[/#546e7a]{voice_label}")
        lines.append(label("tokens", tokens_str))
        if spark:
            lines.append(f"[#546e7a]{'turnos':<9}[/#546e7a][#4fc3f7]{spark}[/#4fc3f7]")
        lines.append(label("costo", cost_str))
        lines.append(label("sesión", session_id))

        lines.append("")
        lines.extend(section("RUTEO"))
        lines.append(label("clase", classification))
        lines.append(label("modo", mode))

        lines.append("")
        lines.extend(section("HERRAMIENTAS"))
        if tools:
            for t in tools:
                lines.append(f"[#4fc3f7]⊙[/#4fc3f7] [#b0bec5]{t}[/#b0bec5]")
        else:
            lines.append("[#455a64]ninguna registrada[/#455a64]")

        return "\n".join(lines)
