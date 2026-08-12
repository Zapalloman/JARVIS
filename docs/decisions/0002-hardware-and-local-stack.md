# ADR 0002 — Local model stack (hardware baseline)

- **Date:** 2026-04-28
- **Status:** Accepted · **Updated 2026-08-11** (hub migrado a macOS)

## Context

Host hardware: NVIDIA GTX 1650 Super (4 GB GDDR6 VRAM), 16 GB DDR4, AMD Ryzen 7 5800X (8c/16t). Tight VRAM but excellent CPU. We need local models for: classifier (always-on), medium-tier execution (on-demand), STT, TTS, wake word, speaker ID.

## Decision

| Role | Choice | Footprint |
|------|--------|-----------|
| LLM runtime | **Ollama** (wraps llama.cpp) | — |
| Classifier (always loaded) | **Llama 3.2 3B** or **Qwen 2.5 3B** in Q4_K_M | ~2 GB VRAM |
| Medium local LLM (on-demand) | **Qwen 2.5 7B Instruct** Q4_K_M with CPU offload | ~4.5 GB total |
| STT | **faster-whisper** (small or medium, INT8) | ~1 GB VRAM |
| TTS | **Piper** (CPU) | <100 MB |
| Wake word | **openWakeWord** (CPU) | <100 MB |
| Speaker verification | **SpeechBrain ECAPA-TDNN** | ~25 MB |

Only one large LLM is loaded at a time; the classifier swaps with the executor when VRAM is tight.

## Update 2026-08-11 — Hub on macOS (Apple M4 Pro)

The owner's primary machine is now a MacBook Pro **M4 Pro / 24 GB unified memory**
(arm64, Metal GPU + 16-core Neural Engine, ~120 GB/s bandwidth). The Arch desktop
(GTX 1650 Super 4 GB / 16 GB RAM) is **demoted to a spare/recovery node**. This
changes the binding constraint:

- **Before:** VRAM 4 GB was the limit — one small LLM loaded at a time, CPU offload
  for 7B, only-on-demand medium models.
- **Now:** 24 GB unified RAM, Metal/NPU acceleration. The local model ceiling rises
  to comfortably hosting a **7B–14B Q4_K_M** alongside the classifier/embedder
  resident. STT (faster-whisper / Parakeet via sherpa-onnx) and TTS (Kokoro) all run
  on the same Metal-backed pool — no more swapping.
- **Ollama stays** as the LLM runtime (arm64/MLX backend, `brew services`).
- **`_graphical_env` / display handling:** macOS GUI apps don't need
  WAYLAND_DISPLAY/DISPLAY injection; the launchd agent runs in the user's login
  session and Chromium-forks (BrowserOS) open on the Aqua session directly.

Consequences of the hardware change:
- The ADR's "VRAM is the binding constraint" sentence no longer applies to the hub;
  it applies only to the retired desktop. Re-benchmark model picks if a 14B proves
  too slow for the always-on classifier on the M4 Pro.
- Model paths under `data/`/`models/` remain outside the repo (D10) — unchanged.

## Alternatives considered

- **llama.cpp directly** instead of Ollama. Rejected for v1: Ollama gives us a stable HTTP API, model management, and pulls. We can swap to raw llama.cpp later without changing the orchestrator (the adapter is the boundary).
- **vLLM**: needs more VRAM than we have, designed for serving.
- **Whisper.cpp**: viable, but faster-whisper with CT2 backend is faster on this GPU.
- **Coqui XTTS** for TTS: better quality (voice cloning) but heavier and slower. Park for Phase 7 if we want a custom voice.

## Consequences

- VRAM is the binding constraint, not RAM. We design the orchestrator to switch LLMs deliberately.
- Specific model picks are revisited in Phase 1 sub-phase 1 (after benchmarking on the actual machine).
- Models are downloaded outside the repo (`models/` is in `.gitignore`).
