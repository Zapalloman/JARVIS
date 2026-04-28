# ADR 0005 — Bilingual ES/EN with speaker recognition

- **Date:** 2026-04-28
- **Status:** Accepted

## Context

User is a Spanish native who works heavily in English; he code-switches naturally. He also wants Jarvis to recognize his voice and refuse instructions from other speakers.

## Decision

- **Bilingual end-to-end.** STT, classifier, LLM prompts, and TTS all support ES + EN.
  - STT: Whisper handles both natively, no special config.
  - LLM system prompt instructs: "Respond in the language the user used in their last turn. Code-switching is welcome."
  - TTS: Piper has high-quality Spanish voices; we pick one Spanish + one English voice from the same family for consistency. Switch dynamically based on response language.
- **Speaker verification (local):** SpeechBrain ECAPA-TDNN. User enrolls 30+ seconds of clean speech once; embeddings stored encrypted. On every voice request:
  - Compute embedding from incoming audio.
  - Cosine-similarity against owner embedding.
  - Threshold (default 0.75, tunable) → accept; below → reject in character.
- **Multi-speaker handling:** in conversations with several people, only the owner's commands trigger actions. Others' speech may be transcribed for context but not acted on (configurable per session).

## Alternatives considered

- **NVIDIA NIM TitaNet for speaker verification.** Better accuracy but cloud dependency conflicts with D4 (biometric never leaves host). Park as future upgrade if a self-hosted NIM container is set up.
- **pyannote.audio.** Comparable to SpeechBrain; pick one in Phase 2 after benchmarking on the user's voice.

## Consequences

- Voiceprint enrollment is a Phase 2 sub-phase (one-time setup, ~5 min UX).
- The owner's voiceprint is the most sensitive piece of data in the system. Encrypted at rest, never logged, never transmitted.
- False rejects must be handled gracefully: if speaker check fails twice in a row, fall back to text confirmation rather than locking the user out.
