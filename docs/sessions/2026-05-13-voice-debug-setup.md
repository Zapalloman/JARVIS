# Session Handoff — 2026-05-13 — Voice debug & environment setup

## Last commit
`db938d7 fix(voice): inhibit VoiceLoop triggers during TTS playback`

## Goal of this session
Fix documented errors from prior session (WIP voice bug + lint), then diagnose
why the voice pipeline wasn't working on the Hub PC. Phase 3d and Raspberry Pi
deferred by user decision — priority is getting voice functional first.

## What was done

### 1. Lint/format fixes committed (`db51650`)
- Removed unused imports across `apps/core` and `apps/host-client`
- Collapsed nested `with` statements (SIM117)
- Fixed `@pytest.fixture()` → `@pytest.fixture` (PT001)
- Added `scipy` to mypy `ignore_missing_imports` (host-client)
- **Functional fix**: `model_name=` parameter in `OpenWakeWordDetector` call inside
  `apps/host-client/src/jarvis_host/main.py` (API changed in v0.4.0)

### 2. Voice acoustic feedback fix committed (`db938d7`)

**Root cause of WIP bug** ("loop stops responding after first voice interaction"):
After sending the transcript to the TUI via `text_sink`, `VoiceLoop` immediately
cycled back to `LISTENING`. While the TUI was playing TTS, the mic picked up the
speaker audio, the VAD re-triggered, and a garbage STT transcript was queued.
This feedback loop caused the pipeline to get confused.

**Fix**: Added `inhibit_listening: asyncio.Event | None = None` to `VoiceLoop`.
When the event is set, any VAD/wake-word/PTT trigger in the LISTENING loop is
silently discarded (vad_streak and prefix chunks reset).

`VoiceController.play_response()` in `apps/tui/src/jarvis_tui/voice.py` now sets
the event before synthesizing TTS and clears it in `finally` — mic is muted while
Jarvis is speaking.

Two new tests added: `test_inhibit_suppresses_vad_trigger`,
`test_inhibit_not_set_does_not_block_trigger`. 81 host-client tests green.

### 3. Environment diagnosis on Hub PC

Ran diagnostics on the Hub PC (archlinux, Ryzen 7, Python 3.12 venv).

| Component | Status |
|---|---|
| PipeWire/PulseAudio | ✅ running (PipeWire 1.6.4) |
| sounddevice (Hub PC) | ✅ works, device 6 = "default" (PipeWire virtual) |
| `faster-whisper` 1.2.1 | ✅ **just installed** in `apps/core` venv via `uv pip install faster-whisper` |
| `piper-tts` 1.4.2 | ✅ **just installed** in `apps/core` venv, but `piper` binary not in PATH |
| `openwakeword` | ❌ blocked — `tflite-runtime` has no wheels for Python 3.12/3.14 |
| `.env` at repo root | ❌ **does not exist** — must be created before TUI will start |
| TTS voice models (.onnx) | ❌ `data/tts_models/` does not exist |

**Audio devices found on Hub PC** (via `sounddevice.query_devices()`):
```
0: HD-Audio Generic: HDMI 0 (hw:0,3)         in:0  out:8
1: HD-Audio Generic: ALC256 Analog (hw:1,0)  in:2  out:2   ← physical mic/speaker
2: hdmi                                       in:0  out:8
3: jack                                       in:2  out:2
4: pipewire                                   in:128 out:128
5: pulse                                      in:32  out:32
6: default                                    in:128 out:128  ← system default
7: Ryzen HD Audio Controller Pro              in:4  out:2
8: Raven/Raven2/Fenghuang HDMI/DP Audio      in:8  out:8
```

Device to use: **`JARVIS_MIC_DEVICE` unset (None = device 6 = system default)** is
simplest. Or set to `1` (ALC256 Analog) for the physical onboard mic.

**Note**: Session ended because user needed to restart notebook to fix audio device
routing (headphones not connecting properly). Testing was not completed.

## What is NOT done (carry-over)

### Immediate priority — smoke tests on Hub PC

1. **Create `.env`** at `/home/javier/coding/JARVIS/.env`:
   ```
   JARVIS_MASTER_KEY=<generate with: python3 -c "import secrets; print(secrets.token_urlsafe(48))">
   OPENROUTER_API_KEY=<your key>
   JARVIS_TIMEZONE=America/Santiago
   # Leave JARVIS_MIC_DEVICE unset to use system default
   ```

2. **Test STT (mic → Whisper)**:
   ```bash
   cd apps/core && uv run python /tmp/test_stt.py
   ```
   Script records 4s, transcribes, prints result.
   The `/tmp/test_stt.py` script was created in this session — recreate if needed:
   see "Diagnostic scripts" section below.

3. **Test audio playback**:
   ```bash
   cd apps/host-client && uv run python /tmp/test_tts.py
   ```
   Plays a 1s 440Hz tone. No TTS model needed.

4. **Test full TUI** (once `.env` exists):
   ```bash
   cd apps/tui && uv run jarvis-tui
   ```
   Voice runs in **PTT-only mode** (no wake word — openwakeword blocked on Python 3.12).
   Press `Ctrl+Space` to record, release to transcribe + send to LLM.

5. **Install `piper` binary for TTS output** (optional, voice works without it):
   ```bash
   # Option A — download pre-built binary from releases
   # https://github.com/rhasspy/piper/releases → piper_linux_x86_64.tar.gz
   # Extract to ~/bin/ or /usr/local/bin/

   # Option B — via pip in the core venv
   cd apps/core && uv pip install piper-tts  # already done, but binary may still be missing
   # The binary is at: apps/core/.venv/bin/piper (check with: ls .venv/bin/piper)
   ```
   Then download a voice model:
   ```bash
   mkdir -p data/tts_models
   # Spanish voice:
   wget -P data/tts_models https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx
   wget -P data/tts_models https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium/es_ES-davefx-medium.onnx.json
   ```

6. **Fix openwakeword for Python 3.12** (optional, PTT works without it):
   Two options:
   - **Option A**: Downgrade the core venv to Python 3.11 (tflite has wheels there).
   - **Option B**: Use `openwakeword` with ONNX runtime instead of tflite.
     The `openwakeword` package supports `onnxruntime` as inference backend — need to
     check if setting `OPENWAKEWORD_INFERENCE_FRAMEWORK=onnx` is enough.
     `onnxruntime` is already installed (pulled in by `faster-whisper`).

### Deferred phases

- **Phase 3d (Productivity connectors)**: deferred by user, along with Raspberry Pi.
  Will be tackled after voice is proven working.
- **Phase 4.1–4.4**: not started.
- **Phase 5**: not started.

## Diagnostic scripts (recreate if /tmp was cleared)

### test_stt.py
```python
"""Record 4s from mic, transcribe with Whisper, print result."""
import asyncio, sys
sys.path.insert(0, "/home/javier/coding/JARVIS/apps/core/src")
sys.path.insert(0, "/home/javier/coding/JARVIS/apps/host-client/src")

async def main():
    from jarvis_host.capture import MicCapture, pcm_to_wav
    from jarvis_core.stt.whisper import WhisperSTTEngine
    print("Loading STT model (small/cpu)...")
    stt = WhisperSTTEngine(model_size="small", device="cpu", compute_type="int8")
    stt._get_model()
    print("Model ready.\n")
    mic = MicCapture(device=None)
    print("Recording 4s — >>> HABLA AHORA <<<")
    chunks = []
    async with mic:
        for i in range(int(4.0 / (1280/16000))):
            chunks.append(await mic.read_chunk())
            if (i+1) % 6 == 0: print(".", end="", flush=True)
    print()
    result = await stt.transcribe(pcm_to_wav(b"".join(chunks), mic.sample_rate))
    print(f"\nTexto: {result.text!r}  |  Idioma: {result.language}")

asyncio.run(main())
```
Run with: `cd apps/core && uv run python /tmp/test_stt.py`

### test_tts.py (audio playback — no model needed)
```python
"""Play a 440Hz tone to verify audio output works."""
import asyncio, sys, io, wave, struct, math
sys.path.insert(0, "/home/javier/coding/JARVIS/apps/host-client/src")

async def main():
    from jarvis_host.player import AudioPlayer
    sr, dur, freq = 16000, 1.0, 440
    n = int(sr * dur)
    pcm = struct.pack(f"<{n}h", *[int(32767 * 0.3 * math.sin(2*math.pi*freq*i/sr)) for i in range(n)])
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr); wf.writeframes(pcm)
    print("Playing 1s 440Hz tone — deberías escuchar un beep...")
    await AudioPlayer(device=None).play(buf.getvalue())
    print("OK")

asyncio.run(main())
```
Run with: `cd apps/host-client && uv run python /tmp/test_tts.py`

## How to retake

1. Run `/retake` — reads this file.
2. Fix audio on Hub PC (restart resolved headphone issue).
3. Create `.env` with `JARVIS_MASTER_KEY` + `OPENROUTER_API_KEY`.
4. Run `test_stt.py` → verify transcription.
5. Run `test_tts.py` → verify playback.
6. Run `jarvis-tui` → test PTT voice flow end-to-end.
7. If all green: proceed to next priority (Phase 3d or another capability).

## Tests / validation status

- `apps/core`: 434 passed, 3 skipped (no regression)
- `apps/host-client`: 81 passed (2 new inhibit tests)
- Voice end-to-end: NOT tested (awaiting audio fix on notebook)

## Token / time budget used

~1h active. Fixes completed; smoke testing pending.
