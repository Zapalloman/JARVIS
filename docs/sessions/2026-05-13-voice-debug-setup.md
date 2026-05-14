# Session handoff — Phase 2 (voice) / PTT debug

## Date / Date range
`2026-05-14`

## Phase / sub-phase
Phase 2 — Voice pipeline (ongoing smoke-test & bug triage on notebook)

## Goal of this session
Get the voice pipeline working end-to-end on the **notebook** (Python 3.14,
G733 headset), treating both devices (notebook + Hub PC) as equal "main" targets
(no local LLMs — cloud APIs only). Fix the "only works once" PTT bug.

## What was done

### 1. Fixed missing `faster-whisper` in TUI venv
- `faster-whisper` is an `[audio]` optional dep of `jarvis-core`; the TUI
  declared `jarvis-core` without extras → import failed silently (lazy load
  inside `_get_model()`).
- **Fix**: Added `"faster-whisper>=1.0"` as a direct dep in
  `apps/tui/pyproject.toml`. `uv sync` pulled `faster-whisper==1.2.1` +
  `onnxruntime==1.26.0`.
- Result: TUI now starts and the first PTT+transcription works.

### 2. Disabled VAD auto-trigger in PTT-only mode (`voice.py`)
- Previous code hardcoded `vad_trigger=True` in `VoiceController.start()`.
  With `openwakeword` unavailable on Python 3.14, the loop runs PTT-only but
  VAD was still active — it captured ambient noise between interactions,
  stealing the capture cycle before the user's second PTT press.
- **Fix**: `vad_trigger=wakeword.is_available` — False on Python 3.14,
  True only when a real wake-word detector is loaded.

### 3. Pre-warm Whisper model in background (`voice.py`)
- Whisper model is lazy-loaded on first transcription (causes multi-second
  freeze on first PTT press).
- **Fix**: `asyncio.ensure_future(asyncio.to_thread(stt._get_model))` fires
  immediately after `VoiceController.start()` so the model loads while the
  user sees "modo voz activo".

### 4. Updated `test_loop.py` (+1 test, renamed 1 test)
- Renamed `test_ptt_released_ends_capture_early` to keep the original
  behavior (both events pre-set → 1-chunk capture → transcribed).
- Added `test_ptt_hold_to_talk_transcribes`: ptt_pressed set, ptt_released
  clear at entry; capture ends via `max_capture_seconds`; asserts transcription.
- **82 host-client tests pass**, 434 core tests pass (3 skipped, no regression).

### 5. Attempted stale-PTT fix — reverted
- Tried to guard against press+release both being set when VoiceLoop detects
  the press (race during PROCESSING of previous utterance) by skipping the
  cycle. This turned out to make things WORSE: in normal use, the user speaks
  and releases before the VoiceLoop reads the next chunk, so both events are
  legitimately set simultaneously → the skip fired on every second PTT.
- **Reverted**. `loop.py` is back to the original trigger logic.

## Decisions taken in this session

- **Both devices are primary targets** — notebook (Python 3.14, no local LLMs,
  G733 headset) and Hub PC (Python 3.12) are both "main". Tests and smoke runs
  must pass on both. The design never assumes Ollama.
- **No VAD in PTT-only mode** — VAD trigger is appropriate only when a real
  wake-word detector is loaded. Hardcoding it to True was an oversight.

## What is NOT done (carry-over)

### PRIMARY BUG — PTT only works once (still unsolved)

**Symptom**: First PTT+speak+release → correct transcription → Jarvis responds.
Second PTT+speak+release → "procesando audio…" shown → no transcription,
no response. Loop is not stuck (TUI still responds to typed input).

**Root cause hypothesis**: The PTT signalling uses `asyncio.Event` which has no
notion of temporal ordering. After the first utterance, the VoiceLoop cycles back
to LISTENING and reads chunks in a tight loop. By the time it reads a chunk and
checks `ptt_pressed.is_set()`, the user has already spoken AND released PTT
(`ptt_released` is also set). The CAPTURING phase reads chunks AFTER this
detection point — missing the user's speech. STT gets silence → energy check
skips → no text → no response.

**Debugging attempted but blocked**: Running `JARVIS_LOG_LEVEL=DEBUG uv run
jarvis-tui 2>/tmp/jarvis.log` failed (TUI crashed in that invocation mode;
not investigated further).

**Option A — targeted fix**: At the moment CAPTURING starts, copy any chunks
already in `MicCapture._queue` as `prefix_chunks` even for PTT trigger (like
VAD does). This would capture speech that arrived before detection.

**Option B — redesign PTT signalling**: Replace `asyncio.Event` pair with an
`asyncio.Queue[str]` carrying `"press"` / `"release"` tokens. VoiceLoop
consumes events in order: wait for "press" → start CAPTURING; wait for
"release" → end CAPTURING. This eliminates the race entirely. Requires
touching `VoiceLoop.__init__`, `VoiceController`, TUI `action_ptt_toggle`,
and all PTT-related tests.

User preference: **try Option A first; fall back to Option B if it doesn't
solve it**.

### Other carry-over (unchanged from previous session)

- `openwakeword` blocked on Python 3.14/3.12 (tflite-runtime no wheels).
  Option B: use `OPENWAKEWORD_INFERENCE_FRAMEWORK=onnx` + `onnxruntime`
  (already installed).
- `piper` binary for TTS output not in PATH / voice models not downloaded.
  `piper-tts` pip package installed but `data/tts_models/` missing.
- Phase 3d (productivity connectors) deferred.
- Phases 4, 5 not started.

## Audio devices on notebook (for reference)

```
0: HD-Audio Generic: HDMI 0 (hw:0,3)        in:0  out:8
1: HD-Audio Generic: ALC256 Analog (hw:1,0)  in:2  out:2   ← onboard
2: G733 Gaming Headset: USB Audio (hw:2,0)   in:1  out:2   ← headset (active)
7: default                                   in:128 out:128  ← PipeWire
```
`JARVIS_MIC_DEVICE` not set → uses device 7 (PipeWire default → G733 if set
as system default).

## How to retake

1. Run `/retake` — reads this file.
2. **Try Option A first** (30 min):
   In `apps/host-client/src/jarvis_host/loop.py`, method `_drain_and_listen`,
   after the PTT trigger breaks the LISTENING loop, pass the chunks currently
   buffered in `self._capture._queue` as `prefix_chunks` to `_capture_utterance`.
   This lets speech spoken before detection be included in STT.
   ```python
   # after ptt_pressed.clear() / break:
   prefix = []
   while not self._capture._queue.empty():
       try:
           prefix.append(self._capture._queue.get_nowait())
       except asyncio.QueueEmpty:
           break
   audio = await self._capture_utterance(prefix_chunks=prefix or None)
   ```
3. Test: `cd apps/tui && uv run jarvis-tui`, do 3 PTT cycles.
4. If Option A doesn't work → **Option B**: refactor PTT signalling to use
   `asyncio.Queue[str]` (see decision notes above).
5. Once PTT reliable: test TTS output (download piper model) and openwakeword.

## Risks / surprises

- `faster-whisper` was NOT in the TUI venv despite being in `jarvis-core`'s
  optional `[audio]` extra — any consumer that needs voice must add it
  directly or use `jarvis-core[audio]`.
- `asyncio.Event` is the wrong primitive for ordered press/release signalling.
  The entire PTT mechanism needs an ordering-aware replacement (Option B).
- TUI cannot easily be run with `2>/tmp/jarvis.log` redirection (Textual
  captures stderr). To capture logs, use `--log-file` if Textual supports it,
  or write a dedicated logging sink to a file from within the app.
- The pre-warm `asyncio.to_thread(stt._get_model)` accesses a private method.
  If `WhisperSTTEngine` is refactored, add a public `warm_up()` coroutine.

## Tests / validation status

- `apps/core`: 434 passed, 3 skipped ✅
- `apps/host-client`: 82 passed ✅
- Manual smoke (notebook, Python 3.14):
  - First PTT: ✅ transcribes, Jarvis responds correctly
  - Second PTT: ❌ "procesando audio…" shown, no response
  - Typed input: ✅ works fine
  - TTS voice output: ❌ not tested (piper binary / models missing)

## Token / time budget used
~1.5h active.
