"""JarvisApp — full-screen Textual TUI for the Jarvis assistant.

Layout (top to bottom, docked):
  [header]          — model, version, live clock, voice indicator
  [conversation]    — scrollable message history (1fr height)
  [thinking]        — animated dots while processing (hidden when idle)
  [log-drawer]      — collapsible audit / router metadata pane
  [status-bar]      — keybinding hints
  [input-bar]       — text input, docked bottom

Keybindings:
  ctrl+c / ctrl+d   quit
  ctrl+l            clear conversation context
  ctrl+r            toggle log drawer
  ctrl+y            copy last assistant response to clipboard
  ctrl+v / f5       toggle continuous voice mode (VAD — habla, pausa, responde)
  ctrl+space        push-to-talk (presiona para grabar, presiona de nuevo para enviar)
  enter             send message
"""

from __future__ import annotations

import asyncio
import contextlib
import re
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import BindingType
from textual.reactive import reactive
from textual.widgets import Input, Static

from jarvis_tui.voice import VoiceController, VoiceState, extract_sentences
from jarvis_tui.widgets import ConversationPane, LogDrawer, NeuralCore, SystemPanel

# Lazy imports from jarvis_core so the TUI can import fast at startup.
_orch_type: type[Any] | None = None


def _get_orchestrator_class() -> type[Any]:
    global _orch_type
    if _orch_type is None:
        from jarvis_core.orchestrator import Orchestrator

        _orch_type = Orchestrator
    return _orch_type


class HeaderTitle(Static):
    """Header title with a subtle breathing pulse on the brand glyph.

    Cycles the cyan accent through 6 brightness levels on a ~4s loop so the
    "◈ JARVIS" lockup feels alive without being distracting. Optional suffix
    (provider hint) is rendered dimmed alongside the title and stays static
    while the glyph breathes.
    """

    # Brighter top end + lower bottom end so the breath is actually visible
    # at rest (the old #27679b..#4fc3f7 range was too tight). Six steps of
    # the same hue, ramping down then back up — gives a smooth in-and-out
    # feel without a hard restart.
    _BREATH_FRAMES: ClassVar[tuple[str, ...]] = (
        "#82e9ff",
        "#4fc3f7",
        "#29b6f6",
        "#0288d1",
        "#29b6f6",
        "#4fc3f7",
    )
    _BASE_TEXT = "◆  J A R V I S"

    def __init__(self, **kwargs: Any) -> None:
        # Render the brightest frame up front so the widget has non-None
        # content before Textual measures it for the first layout pass.
        initial = (
            f"[bold {HeaderTitle._BREATH_FRAMES[0]}]"
            f"{HeaderTitle._BASE_TEXT}"
            f"[/bold {HeaderTitle._BREATH_FRAMES[0]}]"
        )
        super().__init__(initial, **kwargs)
        self._frame_idx = 0
        self._suffix = ""

    def on_mount(self) -> None:
        # 0.7s per frame x 6 frames = ~4.2s breath cycle.
        self.set_interval(0.7, self._tick)

    def set_suffix(self, text: str) -> None:
        """Update the dimmed suffix shown after the title (e.g. provider hint)."""
        self._suffix = text
        self._redraw()

    def _tick(self) -> None:
        self._frame_idx = (self._frame_idx + 1) % len(self._BREATH_FRAMES)
        self._redraw()

    def _redraw(self) -> None:
        color = self._BREATH_FRAMES[self._frame_idx]
        suffix = f"   [dim]{self._suffix}[/dim]" if self._suffix else ""
        self.update(f"[bold {color}]{self._BASE_TEXT}[/bold {color}]{suffix}")


class ScanlineBar(Static):
    """Thin horizontal accent line under the header with a slow sweep.

    A 6-char bright cyan segment travels left to right across an otherwise
    dim line. The full traversal takes ~16s so the motion is subtle — it
    reads as "alive" without competing with the header breath or thinking
    spinner. Inspired by Marvel-HUD style scanlines but kept terminal-modern.
    """

    DEFAULT_CSS = """
    ScanlineBar {
        height: 1;
        background: #0f1923;
        dock: top;
        padding: 0;
    }
    """

    _BASE_COLOR = "#1c2833"
    _SWEEP_COLOR = "#4fc3f7"
    # 200 chars is wider than any sane terminal — Textual clips, so a single
    # buffer string works for any width without re-querying on resize.
    _LINE_WIDTH = 200
    _SWEEP_WIDTH = 6
    _TICK_S = 0.08

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(
            f"[{self._BASE_COLOR}]{'─' * self._LINE_WIDTH}[/{self._BASE_COLOR}]",
            **kwargs,
        )
        # Sweep starts off-screen on the left, slides across, exits on the right.
        self._pos = -self._SWEEP_WIDTH

    def on_mount(self) -> None:
        self.set_interval(self._TICK_S, self._tick)

    def _tick(self) -> None:
        self._pos += 1
        if self._pos >= self._LINE_WIDTH:
            self._pos = -self._SWEEP_WIDTH
        self.update(self._compose_line(self._pos))

    @classmethod
    def _compose_line(cls, pos: int) -> str:
        """Pure function: return the rendered markup for a sweep at `pos`.

        Extracted so unit tests can verify the boundary cases (off-screen
        left, partial entry, fully visible, partial exit) without driving
        an asyncio loop.
        """
        sweep_start = max(0, pos)
        sweep_end = min(cls._LINE_WIDTH, pos + cls._SWEEP_WIDTH)
        sweep_len = max(0, sweep_end - sweep_start)
        if sweep_len == 0:
            return f"[{cls._BASE_COLOR}]{'─' * cls._LINE_WIDTH}[/{cls._BASE_COLOR}]"
        left = "─" * sweep_start
        sweep = "━" * sweep_len
        right = "─" * (cls._LINE_WIDTH - sweep_end)
        return (
            f"[{cls._BASE_COLOR}]{left}[/{cls._BASE_COLOR}]"
            f"[bold {cls._SWEEP_COLOR}]{sweep}[/bold {cls._SWEEP_COLOR}]"
            f"[{cls._BASE_COLOR}]{right}[/{cls._BASE_COLOR}]"
        )


class ThinkingWidget(Static):
    """Animated 'thinking' indicator shown while the LLM call is in-flight."""

    DEFAULT_CSS = """
    ThinkingWidget {
        height: 1;
        padding: 0 2;
        color: #546e7a;
        display: none;
    }
    ThinkingWidget.active {
        display: block;
    }
    """

    _FRAMES: ClassVar[list[str]] = ["◌ ◌ ◌", "● ◌ ◌", "◌ ● ◌", "◌ ◌ ●", "◌ ● ◌", "● ◌ ◌"]

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._frame_idx: int = 0
        self._task: asyncio.Task[None] | None = None

    def show(self) -> None:
        self.add_class("active")
        self._task = asyncio.ensure_future(self._run_frames())

    def hide(self) -> None:
        self.remove_class("active")
        if self._task is not None:
            self._task.cancel()
            self._task = None

    async def _run_frames(self) -> None:
        try:
            while True:
                self.update(f"[dim]{self._FRAMES[self._frame_idx]}[/dim]  procesando…")
                self._frame_idx = (self._frame_idx + 1) % len(self._FRAMES)
                await asyncio.sleep(0.18)
        except asyncio.CancelledError:
            pass


class ClockWidget(Static):
    """Live clock that updates every second."""

    _clock: reactive[str] = reactive("")

    def on_mount(self) -> None:
        self._clock = self._now()
        self.set_interval(1.0, self._tick)

    def _tick(self) -> None:
        self._clock = self._now()
        self.update(self._clock)

    @staticmethod
    def _now() -> str:
        return datetime.now().astimezone().strftime("%H:%M %Z")


class StatusBar(Static):
    DEFAULT_CSS = """
    StatusBar {
        height: 1;
        background: #0f1923;
        color: #37474f;
        padding: 0 2;
        dock: bottom;
    }
    """

    HINTS = (
        "[dim]ctrl+c[/dim] salir  "
        "[dim]ctrl+l[/dim] limpiar  "
        "[dim]ctrl+r[/dim] log  "
        "[dim]ctrl+y[/dim] copiar  "
        "[dim]ctrl+v[/dim] voz continua  "
        "[dim]ctrl+space[/dim] PTT"
    )

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(self.HINTS, **kwargs)

    def on_mount(self) -> None:
        self.update(self.HINTS)


class MetaBar(Static):
    """Always-visible 1-line bar showing last turn's routing metadata."""

    DEFAULT_CSS = """
    MetaBar {
        height: 1;
        background: #0d1117;
        color: #37474f;
        padding: 0 2;
        dock: bottom;
    }
    """

    def set_turn(
        self,
        provider: str,
        classification: str,
        tokens: int | None,
        override_label: str | None = None,
    ) -> None:
        tok_str = f"  ·  {tokens}tok" if tokens else ""
        ov_str = f"  [bold yellow]↑{override_label}[/bold yellow]" if override_label else ""
        self.update(f"[dim]último: {provider}  ·  {classification}{tok_str}[/dim]{ov_str}")


class VoiceIndicator(Static):
    """Live microphone/voice state shown in the header bar.

    Each VoiceState has its own ASCII animation cycle. A single asyncio
    task drives the active animation; switching states cancels the old
    task and starts a new one. OFF clears the widget.
    """

    DEFAULT_CSS = """
    VoiceIndicator {
        width: auto;
        content-align: right middle;
        padding: 0 1;
    }
    """

    # Per state: (frame sequence, seconds per frame, color/style tag).
    # Empty frame tuple → static (no animation), just renders once.
    _ANIMATIONS: ClassVar[dict[str, tuple[tuple[str, ...], float, str]]] = {
        VoiceState.OFF: ((), 0.0, ""),
        VoiceState.LISTENING: (
            ("· · ·  mic", "● · ·  mic", "· ● ·  mic", "· · ●  mic"),
            0.4,
            "green dim",
        ),
        VoiceState.CAPTURING: (
            ("● grabando", "○ grabando"),
            0.25,
            "yellow bold",
        ),
        VoiceState.PROCESSING: (
            ("◐  procesando", "◓  procesando", "◑  procesando", "◒  procesando"),
            0.15,
            "cyan",
        ),
        VoiceState.SPEAKING: (
            ("▁▃▅▃▁ hablando", "▂▄▆▄▂ hablando", "▃▅▇▅▃ hablando", "▂▄▆▄▂ hablando"),
            0.12,
            "blue bold",
        ),
    }

    def __init__(self, **kwargs: Any) -> None:
        super().__init__("", **kwargs)
        self._state: VoiceState = VoiceState.OFF
        self._frame_idx: int = 0
        self._task: asyncio.Task[None] | None = None

    def set_voice_state(self, state: VoiceState) -> None:
        if state == self._state and self._task is not None:
            return
        self._state = state
        self._frame_idx = 0
        if self._task is not None:
            self._task.cancel()
            self._task = None
        frames, interval, _color = self._ANIMATIONS.get(state, ((), 0.0, ""))
        if not frames:
            self.update("")
            return
        self._render_current()
        self._task = asyncio.ensure_future(self._run_animation(interval))

    async def _run_animation(self, interval: float) -> None:
        try:
            while True:
                await asyncio.sleep(interval)
                frames, _interval, _color = self._ANIMATIONS[self._state]
                if not frames:
                    return
                self._frame_idx = (self._frame_idx + 1) % len(frames)
                self._render_current()
        except asyncio.CancelledError:
            pass

    def _render_current(self) -> None:
        self.update(self._format_frame(self._state, self._frame_idx))

    @classmethod
    def _format_frame(cls, state: VoiceState, frame_idx: int) -> str:
        """Pure function: return the markup that would be rendered for
        (state, frame_idx). Extracted so unit tests can exercise the render
        logic without driving an asyncio loop."""
        frames, _interval, color = cls._ANIMATIONS.get(state, ((), 0.0, ""))
        if not frames:
            return ""
        frame = frames[frame_idx % len(frames)]
        if color:
            return f"[{color}]{frame}[/{color}]"
        return frame


class JarvisApp(App[None]):
    """Full-screen terminal UI for Jarvis."""

    CSS = """
    Screen { background: #0a0e14; }

    /* The neural orb is the centerpiece; the conversation transcript is a
       compact pane beneath it (scrolls for long answers). */
    #conversation { height: 34%; }

    /* Header: 3 rows total (top+bottom border + content row) so the title
       has visual weight instead of getting lost in a single line. */
    #header-bar {
        height: 3;
        background: #0a0e14;
        padding: 0 1;
        border: round #4fc3f7;
        dock: top;
        layout: horizontal;
    }

    #header-title {
        width: 1fr;
        color: #4fc3f7;
        text-style: bold;
        content-align: left middle;
    }

    #header-clock {
        width: auto;
        color: #4fc3f7;
        content-align: right middle;
    }

    /* Input bar gets the same rounded cyan frame as the conversation pane.
       The chevron is rendered inside the Input's placeholder/value. */
    #input-bar {
        height: 3;
        background: #0a0e14;
        border: round #1c2833;
        padding: 0;
        dock: bottom;
    }

    #input-bar:focus-within {
        border: round #4fc3f7;
    }

    #input-bar Input {
        background: #0a0e14;
        border: none;
        color: #eceff1;
        padding: 0 1;
    }

    #input-bar Input:focus {
        border: none;
        background: #0a0e14;
    }
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        ("ctrl+c", "quit", "Salir"),
        ("ctrl+d", "quit", "Salir"),
        ("ctrl+l", "clear_context", "Limpiar"),
        ("ctrl+r", "toggle_log", "Log"),
        ("ctrl+y", "copy_last", "Copiar"),
        ("ctrl+v", "toggle_voice", "Voz"),
        ("f5", "toggle_voice", "Voz"),
        ("ctrl+space", "ptt_toggle", "PTT"),
    ]

    def __init__(
        self,
        *,
        config_providers: str | None = None,
        config_router: str | None = None,
        timezone: str | None = None,
    ) -> None:
        super().__init__()
        self._config_providers = config_providers
        self._config_router = config_router
        # Fall back to JARVIS_TIMEZONE from .env / host config so the persona
        # prompt always knows local time without requiring a CLI flag.
        if timezone is None:
            try:
                from jarvis_host.config import get_host_config

                timezone = get_host_config().timezone
            except Exception:
                timezone = None
        self._timezone = timezone
        self._orch: Any | None = None
        self._session_id: str | None = None
        self._last_reply: str = ""
        self._processing = False
        self._idle: asyncio.Event = asyncio.Event()
        self._idle.set()  # not processing at startup
        # Drives the neural orb during text turns (no voice controller running):
        # PROCESSING while the LLM thinks, SPEAKING while the reply streams.
        self._text_turn_state: VoiceState | None = None
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self._voice: VoiceController | None = None
        self._ptt_active: bool = False
        self._voice_watcher_task: asyncio.Task[None] | None = None
        self._confirm_pending: asyncio.Future[bool] | None = None
        # Routing consent (cloud egress of personal-sensitive data, ADR 0004).
        # Asked once interactively, then remembered on disk so Jarvis stays
        # autonomous. Effective value computed at boot from setting OR disk.
        self._consent_personal_cloud: bool = False
        self._consent_state_path: Path | None = None

    # ── Lifecycle ──────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        # Header bar
        with Static(id="header-bar"):
            yield HeaderTitle(id="header-title")
            yield VoiceIndicator(id="voice-indicator")
            yield ClockWidget(id="header-clock")
        yield ScanlineBar(id="scanline")
        # Right-docked HUD telemetry panel (must yield BEFORE the conversation
        # so Textual docks it first and the conversation flows into the
        # remaining width).
        yield SystemPanel(id="system-panel")
        # Jarvis's physical presence: the always-on animated neural orb fills
        # the central space and stays centered; the conversation transcript
        # sits beneath it.
        yield NeuralCore(id="neural-core")
        yield ConversationPane(id="conversation")
        yield ThinkingWidget(id="thinking")
        yield LogDrawer(id="log-drawer")
        yield MetaBar(id="meta-bar")
        yield StatusBar(id="status-bar")
        # Input bar (docked bottom). Chevron is part of the placeholder so
        # the focus point reads as a prompt even before any character.
        with Static(id="input-bar"):
            yield Input(
                placeholder="▌  escribe tu mensaje… (Enter para enviar)",
                id="input",
            )

    async def on_mount(self) -> None:
        self.query_one("#input", Input).focus()
        self._init_orchestrator()
        self.set_interval(0.4, self._refresh_voice_indicator)

    # ── Orchestrator bootstrap ─────────────────────────────────────

    def _init_orchestrator(self) -> None:
        """Lazy-initialise the orchestrator in a background worker."""
        self._boot_orchestrator()

    @work(exclusive=True, thread=False)
    async def _boot_orchestrator(self) -> None:
        log = self.query_one("#log-drawer", LogDrawer)
        try:
            from jarvis_core.config import get_settings
            from jarvis_core.llm.registry import load_registry
            from jarvis_core.memory.crypto import MemoryCipher
            from jarvis_core.memory.db import init_db, make_engine, make_sessionmaker
            from jarvis_core.memory.embedder import make_embedder
            from jarvis_core.memory.knowledge import KnowledgeStore
            from jarvis_core.memory.manager import MemoryManager
            from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder
            from jarvis_core.orchestrator import Orchestrator, make_memory_audit_sink
            from jarvis_core.router.classifier import Classifier
            from jarvis_core.router.loader import load_router_config
            from jarvis_core.router.router import Router

            # Shell + realtime tools are delegated to opencode via cli_agent.
            # Browser tools are registered in-process and drive the owner's real
            # BrowserOS browser over its local MCP server (Paso 3).
            from jarvis_core.tools.builtins import (
                AppLaunchTool,
                CalendarListEventsTool,
                CodingAgentStatusTool,
                CodingAgentTool,
                DriveReadTool,
                DriveSearchTool,
                FileReadTool,
                FileWriteTool,
                GetTimeTool,
                GmailReadTool,
                GmailSearchTool,
                KnowledgeSearchTool,
                ListCodingBackendsTool,
                RecallTool,
            )
            from jarvis_core.tools.builtins.browser import (
                BrowserClickTool,
                BrowserCloseTool,
                BrowserExtractTool,
                BrowserFillTool,
                BrowserOpenTool,
                BrowserSnapshotTool,
            )
            from jarvis_core.tools.dispatcher import ToolDispatcher

            settings = get_settings()
            if not settings.master_key:
                self.query_one("#conversation", ConversationPane).add_error(
                    "JARVIS_MASTER_KEY no definida. Configúrala en .env y reinicia."
                )
                return

            # Resolve config paths (same logic as cli.py).
            from jarvis_core.config import REPO_ROOT

            def _resolve(explicit: str | None, real: str, example: str) -> Path:
                if explicit:
                    p = Path(explicit)
                    return p if p.is_absolute() else (REPO_ROOT / p).resolve()
                r = REPO_ROOT / real
                return r if r.exists() else REPO_ROOT / example

            prov_path = _resolve(
                self._config_providers,
                "config/providers.yaml",
                "config/providers.example.yaml",
            )
            router_path = _resolve(
                self._config_router,
                "config/router.yaml",
                "config/router.example.yaml",
            )

            import os

            from dotenv import dotenv_values
            from jarvis_core.config import ENV_FILE

            env: dict[str, str] = {
                k: v for k, v in dotenv_values(ENV_FILE).items() if v is not None
            }
            env.update(os.environ)

            registry = load_registry(prov_path, env=env)
            matrix = load_router_config(router_path)

            settings.data_dir.mkdir(parents=True, exist_ok=True)
            engine = make_engine(settings.resolved_database_url())
            await init_db(engine)
            sm = make_sessionmaker(engine)
            cipher = MemoryCipher(settings.master_key)
            vec = LanceVectorStore(settings.resolved_lancedb_path(), StubEmbedder(), cipher)
            memory = MemoryManager(sm, vec, cipher)
            audit_sink = make_memory_audit_sink(memory)

            if matrix.classifier_provider == "rule_based":
                from jarvis_core.router.classifier import RuleBasedClassifier

                classifier: Any = RuleBasedClassifier()
            else:
                classifier = Classifier(
                    registry.get(matrix.classifier_provider),
                    model=matrix.classifier_model,
                )
            router = Router(
                get_provider=registry.get,
                classifier=classifier,
                matrix=matrix,
                strict_local_for_personal=settings.strict_local_for_personal,
                audit_sink=audit_sink,
            )
            # Routing consent: pre-granted via setting OR a remembered one-time
            # interactive grant on disk (ADR 0004 + autonomy preference).
            from jarvis_core.consent import is_personal_cloud_consented

            self._consent_state_path = settings.consent_state_path
            self._consent_personal_cloud = settings.consent_personal_cloud or (
                is_personal_cloud_consented(settings.consent_state_path)
            )
            allowed = {a.strip().lower() for a in settings.allowed_apps.split(",") if a.strip()}
            knowledge_store = KnowledgeStore(
                path=settings.resolved_lancedb_path(),
                embedder=make_embedder(settings.embed_model),
                cipher=cipher,
            )

            from jarvis_core.tools.session_consent import SessionConsentCache

            # First "yes" per `confirm` tool holds for this TUI run.
            dispatcher = ToolDispatcher(
                confirmation_provider=SessionConsentCache().wrap(self._tui_confirm)
            )
            dispatcher.register(GetTimeTool())
            dispatcher.register(RecallTool())
            dispatcher.register(FileReadTool(workspace=settings.workspace))
            dispatcher.register(FileWriteTool(workspace=settings.workspace))
            dispatcher.register(
                AppLaunchTool(allowed=allowed, extra_map=settings.parsed_app_commands())
            )
            dispatcher.register(KnowledgeSearchTool(store=knowledge_store))
            dispatcher.register(CodingAgentTool())
            dispatcher.register(CodingAgentStatusTool())
            dispatcher.register(ListCodingBackendsTool())
            # Google Calendar (3d.1) — read-only info tool, kept in-process (not
            # delegated to opencode). Mutations (create events) go through the
            # supervised browser (browser-first policy, 2026-07). Surfaces a
            # setup error until google-auth.
            from jarvis_core.integrations.google.calendar import CalendarClient

            _cal = CalendarClient(
                credentials_path=settings.google_credentials_path,
                token_path=settings.google_token_path,
            )
            dispatcher.register(CalendarListEventsTool(_cal))
            # Gmail (3d.2) — read-only info tools (search/read); drafting and
            # sending go through the supervised browser. Content is untrusted.
            from jarvis_core.integrations.google.gmail import GmailClient

            _gmail = GmailClient(
                credentials_path=settings.google_credentials_path,
                token_path=settings.google_token_path,
            )
            dispatcher.register(GmailSearchTool(_gmail))
            dispatcher.register(GmailReadTool(_gmail))
            # Drive (3d.3) — read-only; file names/contents are untrusted.
            from jarvis_core.integrations.google.drive import DriveClient

            _drive = DriveClient(
                credentials_path=settings.google_credentials_path,
                token_path=settings.google_token_path,
            )
            dispatcher.register(DriveSearchTool(_drive))
            dispatcher.register(DriveReadTool(_drive))
            # Browser tools (Phase 3g.2) — supervised Playwright session.
            dispatcher.register(BrowserOpenTool())
            dispatcher.register(BrowserSnapshotTool())
            dispatcher.register(BrowserClickTool())
            dispatcher.register(BrowserFillTool())
            dispatcher.register(BrowserExtractTool())
            dispatcher.register(BrowserCloseTool())

            self._orch = Orchestrator(
                memory=memory,
                router=router,
                dispatcher=dispatcher,
                timezone=self._timezone,
                owner_email=settings.owner_email,
                prefetch_providers=settings.prefetch_providers,
                prefetch_timeout=settings.prefetch_timeout,
            )
            self._session_id = None
            # Build the browser-intent detector in the background so no user turn
            # pays its ~10-30s cold load — not even the first "hola" (KI-31).
            self.run_worker(self._orch.prewarm(), exclusive=False, group="prewarm")
            log.push("sistema iniciado", highlight=True)
            provider_hint = (
                "rule_based"
                if matrix.classifier_provider == "rule_based"
                else (matrix.classifier_model or matrix.classifier_provider)
            )
            with contextlib.suppress(Exception):
                self.query_one("#header-title", HeaderTitle).set_suffix(provider_hint)

            # Seed the HUD panel with provider + tool list now that everything
            # is wired up. The panel re-renders itself on a 0.4s timer for
            # voice state, so we only push event-driven values here.
            with contextlib.suppress(Exception):
                panel = self.query_one("#system-panel", SystemPanel)
                panel.set_provider(provider_hint)
                panel.set_tools([t.name for t in dispatcher.list_tools()])

            # Autostart continuous voice mode now that the orchestrator is ready.
            # User can still toggle with ctrl+v.
            self._boot_voice(continuous=True)
        except Exception as exc:
            conv = self.query_one("#conversation", ConversationPane)
            conv.add_error(f"error al iniciar: {exc}")
            log.push(f"boot error: {exc}")

    # ── Voice helpers ──────────────────────────────────────────────

    def _refresh_voice_indicator(self) -> None:
        state = self._voice.state if self._voice is not None else VoiceState.OFF
        # The header indicator + HUD "voz" reflect the real audio state.
        with contextlib.suppress(Exception):
            self.query_one("#voice-indicator", VoiceIndicator).set_voice_state(state)
        with contextlib.suppress(Exception):
            self.query_one("#system-panel", SystemPanel).set_voice_state(state)
        # The orb reflects the AI's cognitive state, which also applies to
        # text turns (thinking / responding) when no voice loop is running.
        with contextlib.suppress(Exception):
            self.query_one("#neural-core", NeuralCore).set_voice_state(self._neural_state())

    def _neural_state(self) -> VoiceState:
        """Combine real voice state with text-turn activity for the orb."""
        if self._voice is not None and self._voice.state != VoiceState.OFF:
            return self._voice.state
        return self._text_turn_state or VoiceState.OFF

    def _drive_neural(self, state: VoiceState | None) -> None:
        """Set the text-turn orb state and push it immediately (no 0.4s wait)."""
        self._text_turn_state = state
        with contextlib.suppress(Exception):
            self.query_one("#neural-core", NeuralCore).set_voice_state(self._neural_state())

    @work(exclusive=False, thread=False)
    async def _boot_voice(self, auto_ptt: bool = False, continuous: bool = False) -> None:
        log_w = self.query_one("#log-drawer", LogDrawer)
        log_w.push("iniciando modo voz…")
        self._voice = VoiceController()
        ok, msg = await self._voice.start(continuous=continuous)
        if ok:
            if continuous:
                log_w.push(
                    "modo voz continuo — habla naturalmente, pausa para enviar",
                    highlight=True,
                )
            else:
                log_w.push(
                    "modo voz activo — habla naturalmente, Jarvis te escucha",
                    highlight=True,
                )
            # Use ensure_future so Textual's worker system cannot cancel the watcher.
            self._voice_watcher_task = asyncio.ensure_future(self._run_voice_watcher())
            if auto_ptt:
                # Small delay for the loop to start listening.
                await asyncio.sleep(0.2)
                self._ptt_active = True
                self._voice.ptt_events.put_nowait("press")
                log_w.push("🎙 grabando — habla y presiona ctrl+space para enviar")
        else:
            log_w.push(f"voz no disponible: {msg}")
            self._voice = None

    async def _run_voice_watcher(self) -> None:
        """Read transcripts from voice queue and forward to _send_message.

        Runs as a plain asyncio Task (not a Textual worker) so Textual's
        exclusive-worker cancellation logic cannot kill it accidentally.
        """
        import logging as _logging

        _log = _logging.getLogger("jarvis_tui.voice_watcher")
        try:
            assert self._voice is not None
            while True:
                _log.debug("Waiting for transcript...")
                text = await self._voice.text_queue.get()
                _log.info("Got transcript: %r", text[:60])
                if text.startswith("__status__:"):
                    payload = text[len("__status__:") :]
                    kind, _, msg = payload.partition(":")
                    prefix = "❌" if kind == "error" else "⚠️"
                    self.query_one("#log-drawer", LogDrawer).push(f"{prefix} voz: {msg}")
                    if kind == "error":
                        # Errors must be visible without the drawer open —
                        # a dead voice loop looked like "F5 does nothing".
                        with contextlib.suppress(Exception):
                            self.query_one("#conversation", ConversationPane).add_error(
                                f"voz: {msg}"
                            )
                    continue
                # If a confirmation is pending, a spoken "sí"/"no" answers it.
                # Never start a new (exclusive) turn here — that would cancel the
                # worker holding the gate open and silently drop the tool call.
                if self._consume_for_pending_confirm(text):
                    continue
                # Lever #0: anchor the e2e latency probe on this voice turn.
                self._voice.begin_latency_turn()
                self._send_message(text, _play_tts=True)
        except asyncio.CancelledError:
            _log.info("Voice watcher cancelled (voice stopped)")
        except Exception:
            _log.exception("Voice watcher crashed")

    # ── Message sending ────────────────────────────────────────────

    # Tokens that resolve a pending y/n gate (tool consent or routing consent).
    _CONFIRM_YES = frozenset(
        ["y", "yes", "sí", "si", "s", "ok", "dale", "acepto", "confirmar", "confirmo", "envíalo"]
    )
    _CONFIRM_NO = frozenset(["n", "no", "cancela", "cancelar", "cancélalo", "detente"])

    def _consume_for_pending_confirm(self, text: str) -> bool:
        """If a y/n confirmation is pending, consume this input for it.

        Returns True when a confirmation is pending (so the caller must NOT start
        a new turn). A clear yes/no resolves the gate; anything ambiguous is
        swallowed and ignored — crucially, this stops a stray voice transcript
        (ambient noise, or the user's spoken "sí") from spawning a new
        `exclusive` worker that would cancel the one holding the gate open.
        """
        pending = self._confirm_pending
        if pending is None or pending.done():
            return False
        # Match on word membership (not exact string) so spoken/STT answers like
        # "Sí.", "sí, claro", "sí señor", "dale envíalo" still resolve. NO wins
        # ties ("no, mejor no"). Anything without a yes/no token is swallowed.
        words = set(re.findall(r"\w+", text.lower()))
        if words & self._CONFIRM_NO:
            pending.set_result(False)
            self.query_one("#conversation", ConversationPane).add_system_message(
                "Ejecución cancelada."
            )
        elif words & self._CONFIRM_YES:
            pending.set_result(True)
        else:
            self.query_one("#log-drawer", LogDrawer).push(
                f"confirmación pendiente: responde sí/no (ignoré {text[:30]!r})"
            )
        return True

    @on(Input.Submitted)
    async def handle_submit(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        # Confirmation gate takes priority: y/n resolves a pending tool consent.
        if self._consume_for_pending_confirm(text):
            event.input.clear()
            return
        if not text or self._processing:
            return
        event.input.clear()
        self._send_message(text)

    @work(exclusive=True, thread=False)
    async def _send_message(self, text: str, _play_tts: bool = False) -> None:
        if self._orch is None:
            self.query_one("#conversation", ConversationPane).add_error(
                "Jarvis aún está iniciando…"
            )
            return

        # Barge-in: a new transcript means the user is interrupting; cut any
        # in-flight TTS immediately so we don't keep speaking over them.
        if self._voice is not None:
            self._voice.interrupt()

        self._processing = True
        self._idle.clear()
        conv = self.query_one("#conversation", ConversationPane)
        thinking = self.query_one("#thinking", ThinkingWidget)
        log = self.query_one("#log-drawer", LogDrawer)

        # Show override hint inline if @alias: prefix detected.
        display_text = text
        override_hint: str | None = None
        if text.startswith("@") and ":" in text:
            alias_end = text.index(":")
            alias = text[1:alias_end].strip()
            display_text = text[alias_end + 1 :].strip() or text
            override_hint = alias

        conv.add_user_message(display_text)
        if override_hint:
            log.push(f"override activo: @{override_hint}", highlight=True)
        thinking.show()
        self._drive_neural(VoiceState.PROCESSING)  # orb: "thinking"

        # Streaming TTS: when voice mode triggered the message, pipe
        # sentence-by-sentence into a queue so audio starts ~1s after the
        # first token instead of after the full response.
        tts_queue: asyncio.Queue[str | None] | None = None
        tts_task: asyncio.Task[None] | None = None
        tts_buffer = ""
        if _play_tts and self._voice is not None:
            tts_queue = asyncio.Queue()
            tts_task = asyncio.ensure_future(self._voice.speak_sentences(tts_queue))

        try:
            # begin_stream() resolves session + routes before first token. If
            # the route needs cloud-consent for personal-sensitive data and we
            # don't have it yet, ask once, remember it, and retry.
            handle = await self._begin_stream_with_consent(text, conv, thinking)
            if handle is None:  # consent denied → turn cancelled
                return
            self._session_id = handle.session_id

            thinking.hide()
            conv.begin_assistant_message()
            self._drive_neural(VoiceState.SPEAKING)  # orb: "responding"

            async for chunk in handle:
                conv.append_chunk(chunk)
                if tts_queue is not None:
                    if self._voice is not None:
                        self._voice.latency.mark_first_token()  # no-op after 1st
                    tts_buffer += chunk
                    sentences, tts_buffer = extract_sentences(tts_buffer)
                    for s in sentences:
                        tts_queue.put_nowait(s)

            conv.finish_assistant_message()
            self._last_reply = handle.collected

            await self._orch.persist_stream(handle)

            # For realtime turns, show opencode as the executor (not the chat
            # primary Scout) so the MetaBar reflects what ran.
            needs_rt = handle.decision.classification.needs_realtime
            provider = "opencode" if needs_rt else handle.decision.primary.provider_name
            cls = (
                f"{handle.decision.classification.difficulty}/"
                f"{handle.decision.classification.sensitivity}"
                + (" [realtime]" if needs_rt else "")
            )
            tokens = handle.completion_tokens

            # Determine override label for MetaBar display.
            meta_override: str | None = None
            if handle.override and handle.override.model_override:
                meta_override = handle.override.model_override.split("/")[-1]

            self.query_one("#meta-bar", MetaBar).set_turn(
                provider, cls, tokens, override_label=meta_override
            )
            # Mirror to the HUD panel so the right side reflects the latest
            # turn instead of going stale.
            with contextlib.suppress(Exception):
                panel = self.query_one("#system-panel", SystemPanel)
                panel.set_provider(provider, model="—")
                mode = (
                    "realtime"
                    if needs_rt
                    else ("action" if handle.decision.classification.needs_action_tool else "chat")
                )
                panel.set_turn(
                    classification=(
                        f"{handle.decision.classification.difficulty}/"
                        f"{handle.decision.classification.sensitivity}"
                    ),
                    mode=mode,
                    tokens=tokens,
                )
                panel.set_session(handle.session_id)
            log.push(
                f"session={handle.session_id[:8]}  provider={provider}  "
                f"tokens={tokens or '?'}"
                + (f"  override={meta_override}" if meta_override else ""),
                highlight=True,
            )
            log.push(f"classification: {cls}")
        except Exception as exc:
            thinking.hide()
            conv.add_error(str(exc))
            log.push(f"error: {exc}")
        finally:
            # Flush trailing partial sentence + close the TTS stream so the
            # speak_sentences worker exits cleanly (also on error paths).
            if tts_queue is not None:
                tail = tts_buffer.strip()
                if tail:
                    tts_queue.put_nowait(tail)
                tts_queue.put_nowait(None)
            if tts_task is not None:
                self._bg_tasks.add(tts_task)
                tts_task.add_done_callback(self._bg_tasks.discard)
            self._processing = False
            self._idle.set()
            # Release the orb back to idle (or to live voice state if a voice
            # loop is running and still speaking the reply aloud).
            self._drive_neural(None)

    # ── Actions ────────────────────────────────────────────────────

    async def action_quit(self) -> None:
        # Close the mic stream cleanly so PortAudio's atexit handler does not
        # fire PaUnixMutex_Terminate on a still-open device.
        if self._voice is not None:
            with contextlib.suppress(Exception):
                await self._voice.shutdown()
            self._voice = None
        self.exit()

    async def on_unmount(self) -> None:
        # Defensive: if quit was triggered via a path that bypassed action_quit
        # (e.g. window close), still attempt to release the mic.
        if self._voice is not None:
            with contextlib.suppress(Exception):
                await self._voice.shutdown()
            self._voice = None

    async def action_clear_context(self) -> None:
        self.query_one("#conversation", ConversationPane).clear()
        self._session_id = None
        log = self.query_one("#log-drawer", LogDrawer)
        log.push("contexto limpiado — nueva sesión en el próximo mensaje")

    async def action_toggle_log(self) -> None:
        self.query_one("#log-drawer", LogDrawer).toggle()

    async def action_copy_last(self) -> None:
        if self._last_reply:
            self.copy_to_clipboard(self._last_reply)
            self.query_one("#log-drawer", LogDrawer).push("respuesta copiada al portapapeles")

    async def action_toggle_voice(self) -> None:
        """Toggle continuous voice mode (VAD-triggered, no PTT needed)."""
        if self._voice is not None and self._voice.running:
            self._voice.stop()
            self._voice = None
            self._ptt_active = False
            if self._voice_watcher_task is not None:
                self._voice_watcher_task.cancel()
                self._voice_watcher_task = None
            self.query_one("#log-drawer", LogDrawer).push("modo voz desactivado")
        else:
            self._boot_voice(continuous=True)

    # ── Tool confirmation provider ──────────────────────────────────

    async def _begin_stream_with_consent(
        self, text: str, conv: ConversationPane, thinking: ThinkingWidget
    ) -> Any:
        """begin_stream, asking once for cloud-routing consent if required.

        Returns the StreamHandle, or ``None`` if the owner denied consent. On a
        grant the decision is remembered on disk so we never ask again (ADR 0004
        consent + the autonomy preference).
        """
        from jarvis_core.router.router import ConsentRequiredError

        assert self._orch is not None
        try:
            return await self._orch.begin_stream(
                text, session_id=self._session_id, consent_granted=self._consent_personal_cloud
            )
        except ConsentRequiredError as exc:
            thinking.hide()
            if not await self._ask_routing_consent(exc, conv):
                conv.add_system_message("Ruta cancelada (sin consentimiento).")
                return None
            self._consent_personal_cloud = True
            if self._consent_state_path is not None:
                from jarvis_core.consent import grant_personal_cloud_consent

                with contextlib.suppress(OSError):
                    grant_personal_cloud_consent(self._consent_state_path)
            thinking.show()
            return await self._orch.begin_stream(
                text, session_id=self._session_id, consent_granted=True
            )

    async def _ask_routing_consent(self, exc: Any, conv: ConversationPane) -> bool:
        """y/n gate for cloud egress of personal-sensitive data (reuses _confirm_pending)."""
        provider = exc.decision.primary.provider_name
        sensitivity = exc.decision.classification.sensitivity
        conv.add_system_message(
            f"Esta consulta es [bold]{sensitivity}[/bold] y se enrutaría a "
            f"[bold]{provider}[/bold] (nube). Autorizar envía contenido personal a ese "
            "proveedor; lo recordaré para no volver a preguntar.\n"
            "Escribe [bold green]y[/bold green] para autorizar o "
            "[bold red]n[/bold red] para cancelar."
        )
        loop = asyncio.get_running_loop()
        self._confirm_pending = loop.create_future()
        try:
            return await self._confirm_pending
        finally:
            self._confirm_pending = None

    async def _tui_confirm(self, tool: Any, args: Any, ctx: Any) -> bool:
        """ConfirmationProvider for the TUI: y/n prompt, with remembered consent.

        Once the owner authorizes a tool, the grant is persisted and the tool
        runs without re-prompting (autonomy preference) — one explicit human
        authorization on record (rule 2).
        """
        from jarvis_core.consent import grant_tool_consent, is_tool_consented

        conv = self.query_one("#conversation", ConversationPane)
        # Standing consent: skip the prompt entirely for a previously authorized tool.
        if self._consent_state_path is not None and is_tool_consented(
            self._consent_state_path, tool.name
        ):
            self.query_one("#log-drawer", LogDrawer).push(
                f"{tool.name}: consentimiento recordado, ejecutando"
            )
            return True
        try:
            summary = ", ".join(
                f"{k}={repr(v)[:50]}" for k, v in args.model_dump().items() if v is not None
            )
        except Exception:
            summary = repr(args)
        conv.add_system_message(
            f"Herramienta [bold]{tool.name}[/bold] solicita ejecución.\n"
            f"Args: {summary}\n"
            "Escribe [bold green]y[/bold green] para confirmar (lo recordaré) o "
            "[bold red]n[/bold red] para cancelar."
        )
        loop = asyncio.get_running_loop()
        self._confirm_pending = loop.create_future()
        try:
            granted = await self._confirm_pending
        finally:
            self._confirm_pending = None
        if granted and self._consent_state_path is not None:
            with contextlib.suppress(OSError):
                grant_tool_consent(self._consent_state_path, tool.name)
        return granted

    async def action_ptt_toggle(self) -> None:
        """Push-to-talk: press once to start, press again to stop."""
        if self._voice is None:
            # Boot voice and auto-trigger PTT once ready.
            self._boot_voice(auto_ptt=True)
            return
        if not self._voice.running:
            return
        if not self._ptt_active:
            self._ptt_active = True
            self._voice.ptt_events.put_nowait("press")
            self.query_one("#log-drawer", LogDrawer).push(
                "🎙 grabando — habla y presiona ctrl+space para enviar"
            )
        else:
            self._ptt_active = False
            self._voice.ptt_events.put_nowait("release")
            self.query_one("#log-drawer", LogDrawer).push("procesando audio…")
