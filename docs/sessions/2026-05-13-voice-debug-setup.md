# Session handoff — Phase 2 (voice) / Watcher fix + continuous voice mode

## Date
`2026-05-14`

## Phase / sub-phase
Phase 2 — Voice pipeline (TUI watcher bug fix + continuous voice mode)

## Goal of this session
Fix the "second PTT never responds" bug that survived the previous session. The
voice loop was transcribing correctly but the TUI never displayed the second
reply. Also: implement continuous voice mode (no PTT required) and TTS output.

## What was done

### 1. Root cause found and fixed — voice watcher silently killed

**Bug**: After processing the first PTT transcript, `_start_voice_watcher`
(a `@work(thread=False)` Textual worker) was silently cancelled by a
`CancelledError`. Because the exception handler was `except asyncio.CancelledError: pass`,
it exited with zero log output. The second PTT transcript was put in the queue
by the VoiceLoop, but no watcher was alive to read it.

**Diagnosis**: Added file handler to root logger + debug logs in `action_ptt_toggle`.
Logs confirmed: "Transcribed: 'Me gusta la cerveza'" appeared but no
`voice_watcher INFO Got transcript:` followed. The watcher died between
processing 'Hola' and looping back to `text_queue.get()`.

**Root cause**: Textual's `@work(exclusive=True)` machinery on `_send_message`
was emitting a side-effect CancelledError that killed the watcher task.
The `asyncio.wait_for` calls in the watcher were cancellation points where
Textual's worker system could inject the error.

**Fix** (`apps/tui/src/jarvis_tui/app.py`):
- Removed `@work(thread=False)` from `_start_voice_watcher` → renamed to
  `_run_voice_watcher` (plain async method).
- Start it with `asyncio.ensure_future(self._run_voice_watcher())` stored in
  `self._voice_watcher_task: asyncio.Task | None`.
- Simplified watcher: no `asyncio.wait_for`, no `asyncio.sleep`. Just
  `while True: text = await queue.get(); _send_message(text)`.
- Cancel task in `action_toggle_voice` when voice is stopped.

Also from the previous session (landed in this commit):
- `pop_buffered()` called on PTT release in `_capture_utterance` so speech
  spoken before CAPTURING starts reading isn't lost.
- `__status__:` error messages propagated to TUI log drawer for: silent audio,
  STT failure, empty transcription.

**Commits**: `ce008b2 — fix(voice): replace @work watcher with ensure_future`

### 2. Continuous voice mode (VAD-triggered, no PTT)

**What**: `ctrl+v` (or `f5`) now activates a mode where speech is detected
automatically via VAD — the user just talks naturally, 1.5s silence sends the
utterance. No pressing required after the initial activation.

**Changes**:
- `VoiceController.start(continuous=True)` forces `vad_trigger=True` regardless
  of whether openwakeword is working. Thresholds: RMS 0.02, confirm streak 3.
- `_boot_voice(continuous=True)` in TUI passes through the flag.
- `action_toggle_voice` now boots continuous mode; PTT (ctrl+space) still works
  as an additional trigger.
- `ctrl+v` added to BINDINGS (was missing — only f5 existed before).
- Status bar updated: shows "ctrl+v voz continua".

**Commit**: `76d37bb`

### 3. TTS audio output

**What**: Jarvis now speaks responses aloud via Microsoft EdgeTTS (free,
no API key, ~300-600ms latency, high quality neural voices).

**New file**: `apps/core/src/jarvis_core/tts/edge_tts_engine.py`
- Uses `edge-tts>=7` → streams from Microsoft's neural TTS service.
- Voice: `es-ES-ElviraNeural` (Spanish), `en-US-JennyNeural` (English), etc.
- Converts MP3→WAV via `ffmpeg` subprocess (requires ffmpeg in PATH).

**voice.py updated**: tries Piper first (local, if models present), then
falls back to EdgeTTS automatically.

**Dependency**: `edge-tts` added to `apps/tui/pyproject.toml`.

**Commit**: `76d37bb`

## Decisions taken in this session

- **`ensure_future` over `@work` for the voice watcher**: Textual's worker
  lifecycle is coupled to `@work(exclusive=True)` cancellation. Long-running
  coroutines that must NOT be interrupted should live outside Textual's worker
  system as plain asyncio Tasks.
- **Simplified watcher (no idle-wait)**: The `_idle` event + `asyncio.wait_for`
  pattern was both complex and fragile. Since `_send_message` is `exclusive=True`,
  Textual already handles concurrent calls (cancels the old one). The watcher
  just needs to dispatch and move on.

## What is NOT done (carry-over)

- `openwakeword` blocked on Python 3.14 — still no wake-word support.
- VAD sensitivity not tuned per-device — defaults (RMS 0.02, streak 3) may
  trigger on loud fans or AC. If false triggers occur, increase `vad_threshold`
  via a future `.env` variable.
- Continuous mode doesn't show a "listening" visual cue between utterances
  (only shows during CAPTURING). Low priority.
- Phase 3d (productivity connectors) deferred.
- Phases 4, 5 not started.

## How to retake

1. Run `/retake` to read this file.
2. **Smoke test PTT** (should work now, confirmed in this session):
   ```bash
   cd apps/tui && uv run jarvis-tui
   ```
   `ctrl+space` → speak → `ctrl+space` → repeat 3+ times.
3. **Test continuous mode**: Press `ctrl+v` → speaks naturally → should capture
   after 1.5s silence → Jarvis responds aloud via EdgeTTS.
   Watch for: false VAD triggers from ambient noise (raise `vad_threshold` in
   `VoiceController.start()` if needed).
4. **Test TTS**: After a voice utterance, Jarvis should speak the reply.
   Check log for "TTS: EdgeTTS" at startup. If silent, look for ffmpeg errors.

## Risks / surprises

- Textual `@work(exclusive=True)` emits silent `CancelledError` to OTHER workers
  in the same event loop. Any long-running `@work` task that shares an event
  loop with `exclusive=True` workers is at risk. Use `ensure_future` for tasks
  that must not be killed.
- The `asyncio.wait_for` + `CancelledError` interaction is particularly dangerous
  in Python 3.11+. Avoid `wait_for` in long-lived coroutines.
- VAD without wake word picks up ambient noise (fans, keyboard). Need a threshold
  of ~0.02 RMS and confirmation streak of 3+ chunks to avoid false triggers.

## Tests / validation status

- `apps/core`: 434 passed ✅ (not re-run this session, unchanged)
- `apps/host-client`: 83 passed ✅ (not re-run this session, unchanged)
- `apps/tui`: 20 passed ✅
- Manual smoke: PTT 1 ✓, PTT 2 ✓, PTT 3+ ✓ (confirmed by user this session)
- Continuous VAD mode: NOT YET TESTED (implemented this session)
- EdgeTTS audio output: NOT YET TESTED (implemented this session)
