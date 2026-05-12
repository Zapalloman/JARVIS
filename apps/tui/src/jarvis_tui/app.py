"""JarvisApp — full-screen Textual TUI for the Jarvis assistant.

Layout (top to bottom, docked):
  [header]          — model, version, live clock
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
        "[dim]ctrl+y[/dim] copiar"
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
        self._timezone = timezone
        self._orch: Any | None = None
        self._session_id: str | None = None
        self._last_reply: str = ""
        self._processing = False

    # ── Lifecycle ──────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        # Header bar
        with Static(id="header-bar"):
            yield Label("◈  JARVIS", id="header-title")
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
            from jarvis_core.memory.manager import MemoryManager
            from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder
            from jarvis_core.orchestrator import Orchestrator, make_memory_audit_sink
            from jarvis_core.router.classifier import Classifier
            from jarvis_core.router.loader import load_router_config
            from jarvis_core.router.router import Router
            from jarvis_core.tools.builtins import GetTimeTool, RecallTool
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
            dispatcher = ToolDispatcher()
            dispatcher.register(GetTimeTool())
            dispatcher.register(RecallTool())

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
        except Exception as exc:
            conv = self.query_one("#conversation", ConversationPane)
            conv.add_error(f"error al iniciar: {exc}")
            log.push(f"boot error: {exc}")

    # ── Message sending ────────────────────────────────────────────

    @on(Input.Submitted)
    async def handle_submit(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text or self._processing:
            return
        event.input.clear()
        self._send_message(text)

    @work(exclusive=True, thread=False)
    async def _send_message(self, text: str) -> None:
        if self._orch is None:
            self.query_one("#conversation", ConversationPane).add_error(
                "Jarvis aún está iniciando…"
            )
            return

        self._processing = True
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

            conv.finish_assistant_message()
            self._last_reply = handle.collected

            await self._orch.persist_stream(handle)

            provider = handle.decision.primary.provider_name
            cls = (
                f"{handle.decision.classification.difficulty}/"
                f"{handle.decision.classification.sensitivity}"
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
            self._processing = False

    # ── Actions ────────────────────────────────────────────────────

    async def action_quit(self) -> None:
        self.exit()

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
