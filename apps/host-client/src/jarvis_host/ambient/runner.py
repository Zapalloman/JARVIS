"""AmbientRunner — top-level ambient/meeting mode controller.

Lifecycle:
    start() → spawns the stream loop as a background asyncio Task.
    stop()  → cancels the task and closes the AmbientSession.

Each TranscriptSegment is:
    1. Added to AmbientSession (rolling window).
    2. Evaluated by AmbientTriggers (anti-injection gate, ADR 0011).
    3. If a trigger fires, answer_now() is called and the reply is passed
       to ``on_reply`` (caller handles TTS playback / display).

Hotkey (Ctrl+Shift+A by default):
    While ambient mode is running, pressing the hotkey fires a summary
    request ("¿qué está pasando?").  Start/stop lifecycle is the caller's
    responsibility — the hotkey does NOT toggle ambient mode on/off.

Recording indicator:
    ``is_running`` is True whenever the loop is active.  Callers MUST show
    a visible indicator (currently console print; TUI pane planned in 1.7).

Privacy (ADR 0004 + 0011):
    - Ambient mode is opt-in; start() must be called explicitly.
    - Non-owner transcript content can never trigger actions; this is
      enforced by AmbientTriggers, not by the runner.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from jarvis_core.ambient.session import AmbientSession
from jarvis_core.ambient.triggers import AmbientTriggers

from .transcript_stream import TranscriptStream

log = logging.getLogger(__name__)

_DEFAULT_HOTKEY = "<ctrl>+<shift>+a"
_DEFAULT_SUMMARY_QUESTION = "¿qué está pasando en la conversación?"


class AmbientRunner:
    """Orchestrates the ambient audio loop, session window, and trigger handling.

    Args:
        stream:    TranscriptStream that yields diarized segments.
        session:   AmbientSession accumulating the rolling window.
        triggers:  AmbientTriggers enforcing the anti-injection gate.
        on_reply:  Async callback invoked with Jarvis's reply text.
                   The caller is responsible for TTS playback and display.
        hotkey:    pynput hotkey string for the quick-summary trigger.
    """

    def __init__(
        self,
        *,
        stream: TranscriptStream,
        session: AmbientSession,
        triggers: AmbientTriggers,
        on_reply: Callable[[str], Awaitable[None]],
        hotkey: str = _DEFAULT_HOTKEY,
    ) -> None:
        self._stream = stream
        self._session = session
        self._triggers = triggers
        self._on_reply = on_reply
        self._hotkey_str = hotkey
        self._task: asyncio.Task[None] | None = None
        self._hotkey_event: asyncio.Event = asyncio.Event()
        self._hotkey_listener: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None

    # ── public API ─────────────────────────────────────────────────────────────

    @property
    def is_running(self) -> bool:
        """True while the ambient loop is active (use as recording indicator)."""
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        """Start the ambient loop as a background task. No-op if already running."""
        if self.is_running:
            return

        self._loop = asyncio.get_running_loop()
        self._hotkey_event.clear()
        self._start_hotkey_listener()

        self._task = asyncio.create_task(self._run_loop(), name="ambient-loop")
        log.info("Ambient mode started — recording indicator ON")
        print("[JARVIS AMBIENT] RECORDING — modo ambient activado")  # visible indicator

    async def stop(self) -> None:
        """Stop the ambient loop and close the session."""
        self._stop_hotkey_listener()

        if self._task is not None and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None
        self._session.close()
        log.info("Ambient mode stopped")
        print("[JARVIS AMBIENT] STOPPED — modo ambient desactivado")  # visible indicator

    # ── hotkey listener (runs in a pynput thread) ──────────────────────────────

    def _start_hotkey_listener(self) -> None:
        try:
            from pynput import keyboard

            def _on_activate() -> None:
                if self._loop is not None:
                    self._loop.call_soon_threadsafe(self._hotkey_event.set)

            self._hotkey_listener = keyboard.GlobalHotKeys(
                {self._hotkey_str: _on_activate}
            )
            self._hotkey_listener.start()
        except Exception:
            log.warning("Could not start hotkey listener — hotkey trigger disabled")
            self._hotkey_listener = None

    def _stop_hotkey_listener(self) -> None:
        if self._hotkey_listener is not None:
            with contextlib.suppress(Exception):
                self._hotkey_listener.stop()
            self._hotkey_listener = None

    # ── main loop ──────────────────────────────────────────────────────────────

    async def _run_loop(self) -> None:
        try:
            async for segment in self._stream.segments():
                hotkey_active = self._hotkey_event.is_set()
                if hotkey_active:
                    self._hotkey_event.clear()

                self._session.add_segment(segment)

                event = self._triggers.process_segment(
                    segment.text,
                    is_owner=segment.is_owner,
                    hotkey_active=hotkey_active,
                    t_start=segment.t_start,
                )

                if event is None:
                    continue

                question = event.text.strip() or _DEFAULT_SUMMARY_QUESTION
                log.info("Ambient trigger (%s): %r", event.kind, question)

                try:
                    reply = await self._session.answer_now(question)
                    await self._on_reply(reply)
                except Exception:
                    log.exception("answer_now failed for ambient trigger")

        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Unhandled error in ambient loop")
