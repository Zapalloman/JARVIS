# Session handoff — Phase 2.5 / Voice loop on host

## Date
2026-05-08

## Phase / sub-phase
Phase 2.5 — Voice loop on host

## Goal of this session
Wire all four Phase 2 components (STT 2.1, TTS 2.2, wake word 2.3, speaker 2.4)
into a running host-client voice loop. Produce `jarvis-host` (loop entry point)
and `jarvis-enroll` (voiceprint enrollment wizard).

## What was done

### New package: `apps/host-client/`

| File | Purpose |
|------|---------|
| `pyproject.toml` | `jarvis-host` package; depends on `jarvis-core` (editable), `sounddevice`, `numpy`, `pynput`, `typer` |
| `README.md` | Package readme |
| `src/jarvis_host/__init__.py` | Package init |
| `src/jarvis_host/py.typed` | PEP 561 marker |
| `src/jarvis_host/config.py` | `HostConfig(BaseSettings)` — mic/speaker device, VAD params, PTT key, enroll duration |
| `src/jarvis_host/capture.py` | `MicCapture` async context manager + `pcm_to_wav` helper |
| `src/jarvis_host/player.py` | `AudioPlayer.play(wav_bytes)` — plays via sounddevice in thread |
| `src/jarvis_host/loop.py` | `VoiceLoop` state machine + `LoopState` enum |
| `src/jarvis_host/main.py` | CLI entry points: `jarvis-host` (loop) and `jarvis-enroll` (enrollment) |
| `tests/conftest.py` | Stubs sounddevice/pynput for CI (no hardware needed) |
| `tests/test_capture.py` | 8 tests: `pcm_to_wav` roundtrip, `MicCapture` chunk delivery and drain |
| `tests/test_player.py` | 5 tests: WAV decode, device/rate passthrough |
| `tests/test_loop.py` | 15 tests: state machine, speaker rejection, PTT, VAD, session persistence |

### Files modified

| File | Change |
|------|--------|
| `apps/core/pyproject.toml` | `requires-python` → `<3.15` (Python 3.14 on notebook) |
| `apps/tui/pyproject.toml` | Same `<3.15` update |

## Design summary

### VoiceLoop state machine (`loop.py`)

```
IDLE/LISTENING → (wake word OR PTT press) → CAPTURING
CAPTURING      → (VAD silence OR PTT release OR max duration) → PROCESSING
PROCESSING     → (STT → speaker verify → orchestrator) → SPEAKING
SPEAKING       → (TTS synthesize + playback) → LISTENING (outer loop repeats)
```

**Speaker rejection gate:**
- If not enrolled → skip verification (allows enrollment without voice-gating self)
- If rejected and `consecutive_failures < 2` → log warning, drop utterance
- If rejected and `consecutive_failures >= 2` → log hard warning, drop utterance

**VAD:** RMS energy of each int16 chunk, normalised to [0,1]. Silence when RMS < threshold for `silence_seconds` of consecutive chunks.

**PTT hold-to-talk:** `ptt_pressed` event triggers start of capture; `ptt_released` event (checked after each captured chunk) triggers end.

**Stale audio drain:** At the start of each outer cycle, `capture.drain()` discards audio captured while speaking/processing (prevents wake-word false positives from echo).

### MicCapture (`capture.py`)

- `sounddevice.RawInputStream` with int16, mono, 16 kHz, 1280-sample blocks.
- C callback → `loop.call_soon_threadsafe(queue.put_nowait, chunk)` → asyncio queue.
- `pcm_to_wav(pcm, sample_rate)` wraps raw PCM in a RIFF/WAV container (needed by
  both faster-whisper and SpeechBrain which expect a file format, not raw samples).

### AudioPlayer (`player.py`)

- `asyncio.to_thread(_play_blocking, ...)` so the event loop is not blocked.
- `sounddevice.play(np.int16_array, rate) + sounddevice.wait()`.

### CLI wiring (`main.py`)

- `jarvis-host`: full orchestrator stack (mirrors `jarvis_core.cli._run`), builds
  MicCapture + AudioPlayer + VoiceLoop, runs under `async with capture:`.
- `jarvis-enroll`: records `enroll_duration_seconds` of audio, wraps in WAV,
  calls `SpeechBrainVerifier.enroll(wav)`.
- PTT: `pynput.keyboard.Listener` in daemon thread; events bridged via
  `loop.call_soon_threadsafe`.

### Config keys added (`HostConfig`)

| Key | Default |
|-----|---------|
| `JARVIS_MIC_DEVICE` | `None` (system default) |
| `JARVIS_SPEAKER_DEVICE` | `None` |
| `JARVIS_SAMPLE_RATE` | `16000` |
| `JARVIS_CHUNK_SAMPLES` | `1280` (80 ms @ 16 kHz) |
| `JARVIS_SILENCE_THRESHOLD` | `0.01` RMS |
| `JARVIS_SILENCE_SECONDS` | `1.5` |
| `JARVIS_MAX_CAPTURE_SECONDS` | `30.0` |
| `JARVIS_PTT_KEY` | `"space"` |
| `JARVIS_ENROLL_DURATION` | `30.0` |
| `JARVIS_SESSION_ID` | `None` |
| `JARVIS_TIMEZONE` | `None` |

## What is NOT done (carry-over)

- **Manual smoke test** — deferred to Hub PC with audio hardware + models installed.
- **Threshold tuning** — VAD threshold 0.01 and 1.5s silence are defaults; may need
  calibration in a noisy room.
- **TUI integration** — Phase 2.6 or later: add voice status indicator to the TUI.
- **Ambient / meeting mode** — Phase 2.6.

## How to retake

1. Read this handoff.
2. Next phase: **2.6 — Ambient / meeting mode** (size L, two sessions) OR pivot to
   **Phase 3** capabilities (OS control, browser, productivity tools).
3. Manual smoke test for 2.5: on Hub PC with models installed —
   - `cd apps/host-client && uv sync && uv run jarvis-enroll`
   - `uv run jarvis-host`
   - Say "hey Jarvis" and verify the full pipeline.

## Risks / surprises

- Python 3.14 is now the system Python on the notebook; `requires-python` bumped to
  `<3.15` in `core`, `tui`, and `host-client`.
- sounddevice + pynput needed system libs (`evdev`, `python-xlib`) — auto-installed by pip.
- The `pcm_to_wav` wrapper is critical: both faster-whisper and SpeechBrain need a
  WAV container, not raw PCM bytes.
- `VoiceLoop` does NOT own the `MicCapture` lifetime — caller opens `async with capture:`
  before calling `voice_loop.run()`. This keeps the API composable and testable.

## Tests / validation status

- 28 tests (host-client): ✅ `28 passed in 2.32s`
- mypy / ruff: not run (no uv/mypy in notebook env) — will run on Hub
- Manual smoke: deferred

## Token / time budget used
~75 min active. Within M (90 min) estimate.
