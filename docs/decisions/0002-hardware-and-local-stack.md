# ADR 0002 — Local model stack for GTX 1650 Super 4GB

- **Date:** 2026-04-28
- **Status:** Accepted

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

## Alternatives considered

- **llama.cpp directly** instead of Ollama. Rejected for v1: Ollama gives us a stable HTTP API, model management, and pulls. We can swap to raw llama.cpp later without changing the orchestrator (the adapter is the boundary).
- **vLLM**: needs more VRAM than we have, designed for serving.
- **Whisper.cpp**: viable, but faster-whisper with CT2 backend is faster on this GPU.
- **Coqui XTTS** for TTS: better quality (voice cloning) but heavier and slower. Park for Phase 7 if we want a custom voice.

## Consequences

- VRAM is the binding constraint, not RAM. We design the orchestrator to switch LLMs deliberately.
- Specific model picks are revisited in Phase 1 sub-phase 1 (after benchmarking on the actual machine).
- Models are downloaded outside the repo (`models/` is in `.gitignore`).
