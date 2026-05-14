# Session handoff — Phase 2 (voice) / Groq STT + PTT Queue fix

## Date
`2026-05-14`

## Phase / sub-phase
Phase 2 — Voice pipeline (STT backend swap + PTT race condition fix)

## Goal of this session
1. Replace slow local Whisper (6s on CPU) with Groq cloud STT (~300ms).
2. Fix "PTT only works once" bug (root cause: asyncio.Event race condition).

## What was done

### 1. Groq STT backend added

**Why it's fast**: Groq runs `whisper-large-v3-turbo` on LPU hardware at
~216x real-time. Round-trip for a 3-5s clip: ~200-400ms. Free tier: 2000
req/day, 7200s audio/hour — plenty for personal use.

**New files / changes:**
- `apps/core/src/jarvis_core/stt/groq_engine.py` — `GroqSTTEngine` class,
  uses `groq.AsyncGroq` (natively async, no thread pool needed).
- `apps/core/src/jarvis_core/config.py` — added `GROQ_API_KEY` and
  `JARVIS_STT_BACKEND` (default `"whisper"`, set to `"groq"` to activate).
- `apps/tui/src/jarvis_tui/voice.py` — selects Groq if backend is `"groq"`
  and key is set; skips Whisper pre-warm when using Groq.
- `apps/core/pyproject.toml` + `apps/tui/pyproject.toml` — `groq>=0.9` added.
- `.env` — `JARVIS_STT_BACKEND=groq` + `GROQ_API_KEY=gsk_...` already set.

**Comparison considered (from web research):**
- Kimi Audio: no dedicated STT API endpoint, not suitable.
- DeepSeek: no audio API at all.
- Groq whisper-large-v3-turbo: winner for batch PTT use case.
- Deepgram Nova-3: best for streaming (real-time typing-while-speaking),
  overkill for PTT; consider if ever switching to streaming mode.

### 2. PTT "only works once" bug — fixed

**Root cause** (confirmed):
- `asyncio.Event` pair has no temporal ordering.
- Sequence: PTT 1 processed → loop cycles back → `drain()` called → user's
  PTT 2 audio is erased → loop detects stale `ptt_pressed.is_set()` → captures
  silence → energy check skips STT → no response.

**Fix (Option B from handoff, extended with drain-skip logic):**
- Replaced `ptt_pressed: asyncio.Event` + `ptt_released: asyncio.Event` with
  a single `ptt_events: asyncio.Queue[str]` carrying `"press"` / `"release"`.
- In `_drain_and_listen()`, BEFORE calling `drain()`:
  - Drain the event queue into a list to inspect without reordering.
  - If first event is `"press"` AND `capture.pop_buffered()` returns audio:
    → Skip `drain()`, use buffered audio as `prefix_chunks` in CAPTURING.
  - Otherwise: put events back in original order, drain normally.
- In `_capture_utterance()`: added pre-read release check (with `chunks`
  non-empty guard) so a pre-queued "release" doesn't stall on `read_chunk()`.
- `MicCapture.pop_buffered()` — new public method, returns + clears buffer.

**Files changed:**
- `apps/host-client/src/jarvis_host/capture.py` — `pop_buffered()`
- `apps/host-client/src/jarvis_host/loop.py` — Queue PTT + fast-track path
- `apps/host-client/src/jarvis_host/main.py` — `_setup_ptt` returns `Queue`
- `apps/tui/src/jarvis_tui/voice.py` — exposes `ptt_events: Queue`
- `apps/tui/src/jarvis_tui/app.py` — `put_nowait("press"/"release")`
- `apps/host-client/tests/test_loop.py` — +1 regression test for the bug,
  3 existing PTT tests updated to Queue API

## Tests / validation status

- `apps/core`: 434 passed, 3 skipped ✅
- `apps/host-client`: 83 passed (1 new test added) ✅
- Manual smoke (notebook, Python 3.14): **NOT YET RUN** — user restarted
  notebook immediately after commit.

## How to retake

1. Run `/retake` to read this file.
2. **Smoke test Groq STT + PTT fix:**
   ```bash
   cd apps/tui && uv run jarvis-tui
   ```
   - Activate voice: `ctrl+v`
   - PTT 1: `ctrl+space` → speak → `ctrl+space` → expect response in <1s
   - PTT 2: same → expect response (this was broken before, should work now)
   - PTT 3+: keep testing to confirm no regression
3. **If Groq key not working** (400/401 error in logs):
   - Check `.env`: `GROQ_API_KEY=gsk_...` must be set and valid.
   - Test key: `curl https://api.groq.com/openai/v1/models -H "Authorization: Bearer $GROQ_API_KEY"`
4. **If PTT still broken after fix**: the fast-track path may need tuning.
   Enable debug logs: `JARVIS_LOG_LEVEL=DEBUG` in `.env`, then check
   `/tmp/jarvis_debug.log` (see Risks below for how to capture TUI logs).
5. **After PTT verified**: test TTS output (piper model still missing).
   Download: `python scripts/download_tts_models.py` (if script exists) or
   manually download `es_ES-davefx-medium.onnx` to `data/tts_models/`.

## Remaining carry-over (unchanged)

- `openwakeword` blocked on Python 3.14 — use `OPENWAKEWORD_INFERENCE_FRAMEWORK=onnx`.
- `piper` TTS binary/models missing: `data/tts_models/` directory empty.
- Phase 3d (productivity connectors) deferred.
- Phases 4, 5 not started.

## Architecture decisions made this session

- **Groq as STT backend on notebook**: notebook has no CUDA (0 devices),
  so local Whisper runs on CPU (~6s). Groq cloud at ~300ms is 20x faster.
  Both backends remain supported; switch via `JARVIS_STT_BACKEND` in `.env`.
- **Queue over Event for PTT**: asyncio.Event has no temporal ordering — the
  wrong primitive for press/release signalling. Queue is the correct one.

## Commit

`dc0b138` — feat(voice): Groq STT backend + PTT Queue fix

## Risks / notes

- Groq free tier: 2000 req/day. For heavy use, consider caching or switching
  to paid. Paid pricing: $0.04/hr audio (whisper-large-v3-turbo).
- TUI log capture: Textual captures stderr. To see debug logs, add a file
  handler or use `TEXTUAL_LOG_LEVEL` env var if Textual supports it.
- `GroqSTTEngine` language field: Groq returns ISO 639-1 codes ("es", "en").
  If you see wrong language detection, pin `language="es"` in `.env` via
  a future `JARVIS_STT_LANGUAGE` setting.
- `pop_buffered()` accesses the internal queue of `MicCapture`. If
  `MicCapture` is refactored to use a different buffer, update `loop.py` too.
