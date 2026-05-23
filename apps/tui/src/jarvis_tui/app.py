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
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import BindingType
from textual.reactive import reactive
from textual.widgets import Input, Label, Static

from jarvis_tui.voice import VoiceController, VoiceState, extract_sentences
from jarvis_tui.widgets import ConversationPane, LogDrawer

# Lazy imports from jarvis_core so the TUI can import fast at startup.
_orch_type: type[Any] | None = None


def _get_orchestrator_class() -> type[Any]:
    global _orch_type
    if _orch_type is None:
        from jarvis_core.orchestrator import Orchestrator

        _orch_type = Orchestrator
    return _orch_type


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
    """Live microphone/voice state shown in the header bar."""

    DEFAULT_CSS = """
    VoiceIndicator {
        width: auto;
        content-align: right middle;
        padding: 0 1;
    }
    """

    _LABELS: ClassVar[dict[str, str]] = {
        VoiceState.OFF: "",
        VoiceState.LISTENING: "[green dim]◎ mic[/green dim]",
        VoiceState.CAPTURING: "[yellow bold]● grabando[/yellow bold]",
        VoiceState.PROCESSING: "[cyan dim]◌ mic[/cyan dim]",
        VoiceState.SPEAKING: "[blue bold]♪ hablando[/blue bold]",
    }

    def set_voice_state(self, state: VoiceState) -> None:
        self.update(self._LABELS.get(state, ""))


class JarvisApp(App[None]):
    """Full-screen terminal UI for Jarvis."""

    CSS = """
    Screen { background: #0a0e14; }

    #header-bar {
        height: 1;
        background: #0f1923;
        padding: 0 2;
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
        color: #455a64;
        content-align: right middle;
    }

    #input-bar {
        height: 3;
        background: #0f1923;
        border-top: solid #1c2833;
        padding: 0 1;
        dock: bottom;
    }

    #input-bar Input {
        background: #0f1923;
        border: none;
        color: #eceff1;
        padding: 0 1;
    }

    #input-bar Input:focus {
        border: none;
        background: #0f1923;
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
        self._bg_tasks: set[asyncio.Task[Any]] = set()
        self._voice: VoiceController | None = None
        self._ptt_active: bool = False
        self._voice_watcher_task: asyncio.Task[None] | None = None
        self._confirm_pending: asyncio.Future[bool] | None = None

    # ── Lifecycle ──────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        # Header bar
        with Static(id="header-bar"):
            yield Label("◈  JARVIS", id="header-title")
            yield VoiceIndicator(id="voice-indicator")
            yield ClockWidget(id="header-clock")
        # Main conversation area
        yield ConversationPane(id="conversation")
        yield ThinkingWidget(id="thinking")
        yield LogDrawer(id="log-drawer")
        yield MetaBar(id="meta-bar")
        yield StatusBar(id="status-bar")
        # Input bar (docked bottom)
        with Static(id="input-bar"):
            yield Input(placeholder="escribe tu mensaje… (Enter para enviar)", id="input")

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
            from jarvis_core.tools.builtins import (
                AppLaunchTool,
                BrowserClickTool,
                BrowserCloseTool,
                BrowserExtractTool,
                BrowserFillTool,
                BrowserOpenTool,
                CodeRunTool,
                CodingAgentStatusTool,
                CodingAgentTool,
                FileReadTool,
                FileWriteTool,
                GetTimeTool,
                KnowledgeSearchTool,
                ListCodingBackendsTool,
                RecallTool,
                ShellRunTool,
                WebFetchTool,
                WebSearchTool,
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
            allowed = {a.strip().lower() for a in settings.allowed_apps.split(",") if a.strip()}
            knowledge_store = KnowledgeStore(
                path=settings.resolved_lancedb_path(),
                embedder=make_embedder(settings.embed_model),
                cipher=cipher,
            )

            dispatcher = ToolDispatcher(confirmation_provider=self._tui_confirm)
            dispatcher.register(GetTimeTool())
            dispatcher.register(RecallTool())
            dispatcher.register(ShellRunTool(workspace=settings.workspace))
            dispatcher.register(FileReadTool(workspace=settings.workspace))
            dispatcher.register(FileWriteTool(workspace=settings.workspace))
            dispatcher.register(AppLaunchTool(allowed=allowed))
            dispatcher.register(WebFetchTool())
            dispatcher.register(WebSearchTool())
            dispatcher.register(KnowledgeSearchTool(store=knowledge_store))
            dispatcher.register(CodeRunTool())
            dispatcher.register(BrowserOpenTool())
            dispatcher.register(BrowserClickTool())
            dispatcher.register(BrowserExtractTool())
            dispatcher.register(BrowserFillTool())
            dispatcher.register(BrowserCloseTool())
            dispatcher.register(CodingAgentTool())
            dispatcher.register(CodingAgentStatusTool())
            dispatcher.register(ListCodingBackendsTool())

            self._orch = Orchestrator(
                memory=memory,
                router=router,
                dispatcher=dispatcher,
                timezone=self._timezone,
            )
            self._session_id = None
            log.push("sistema iniciado", highlight=True)
            provider_hint = (
                "rule_based"
                if matrix.classifier_provider == "rule_based"
                else (matrix.classifier_model or matrix.classifier_provider)
            )
            with contextlib.suppress(Exception):
                self.query_one("#header-title", Label).update(
                    f"◈  JARVIS   [dim]{provider_hint}[/dim]"
                )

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
        with contextlib.suppress(Exception):
            self.query_one("#voice-indicator", VoiceIndicator).set_voice_state(state)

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
                    continue
                self._send_message(text, _play_tts=True)
        except asyncio.CancelledError:
            _log.info("Voice watcher cancelled (voice stopped)")
        except Exception:
            _log.exception("Voice watcher crashed")

    # ── Message sending ────────────────────────────────────────────

    @on(Input.Submitted)
    async def handle_submit(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        # Confirmation gate takes priority: y/n resolves a pending tool consent.
        if self._confirm_pending is not None and not self._confirm_pending.done():
            event.input.clear()
            granted = text.lower() in ("y", "yes", "sí", "si", "s")
            self._confirm_pending.set_result(granted)
            if not granted:
                self.query_one("#conversation", ConversationPane).add_system_message(
                    "Ejecución cancelada."
                )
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
            # begin_stream() resolves session + routes before first token.
            handle = await self._orch.begin_stream(
                text,
                session_id=self._session_id,
                consent_granted=False,
            )
            self._session_id = handle.session_id

            thinking.hide()
            conv.begin_assistant_message()

            async for chunk in handle:
                conv.append_chunk(chunk)
                if tts_queue is not None:
                    tts_buffer += chunk
                    sentences, tts_buffer = extract_sentences(tts_buffer)
                    for s in sentences:
                        tts_queue.put_nowait(s)

            conv.finish_assistant_message()
            self._last_reply = handle.collected

            await self._orch.persist_stream(handle)

            # For tool turns, show the actual tool executor (Kimi K2.6) rather
            # than the chat primary (Scout) so the MetaBar reflects what ran.
            if (
                handle.decision.tools_primary is not None
                and handle.decision.classification.needs_tools
            ):
                provider = handle.decision.tools_primary.provider_name
            else:
                provider = handle.decision.primary.provider_name
            cls = (
                f"{handle.decision.classification.difficulty}/"
                f"{handle.decision.classification.sensitivity}"
                + (" [tools]" if handle.decision.classification.needs_tools else "")
            )
            tokens = handle.completion_tokens

            # Determine override label for MetaBar display.
            meta_override: str | None = None
            if handle.override and handle.override.model_override:
                meta_override = handle.override.model_override.split("/")[-1]

            self.query_one("#meta-bar", MetaBar).set_turn(
                provider, cls, tokens, override_label=meta_override
            )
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

    async def _tui_confirm(self, tool: Any, args: Any, ctx: Any) -> bool:
        """ConfirmationProvider for the TUI: shows a y/n prompt in the conversation."""
        conv = self.query_one("#conversation", ConversationPane)
        try:
            summary = ", ".join(
                f"{k}={repr(v)[:50]}" for k, v in args.model_dump().items() if v is not None
            )
        except Exception:
            summary = repr(args)
        conv.add_system_message(
            f"Herramienta [bold]{tool.name}[/bold] solicita ejecución.\n"
            f"Args: {summary}\n"
            "Escribe [bold green]y[/bold green] para confirmar o "
            "[bold red]n[/bold red] para cancelar."
        )
        loop = asyncio.get_running_loop()
        self._confirm_pending = loop.create_future()
        try:
            return await self._confirm_pending
        finally:
            self._confirm_pending = None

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
