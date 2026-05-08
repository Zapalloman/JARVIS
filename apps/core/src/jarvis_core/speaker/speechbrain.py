"""SpeechBrain ECAPA-TDNN speaker verifier."""

from __future__ import annotations

import asyncio
import io
import logging
from pathlib import Path
from typing import Any

import numpy as np

from .base import SpeakerVerifier, VerificationResult
from .store import load_voiceprint, save_voiceprint

log = logging.getLogger(__name__)

_SPEECHBRAIN_SOURCE = "speechbrain/spkrec-ecapa-voxceleb"
_TARGET_SR = 16_000


class SpeechBrainVerifier(SpeakerVerifier):
    """Speaker verifier backed by SpeechBrain ECAPA-TDNN.

    The model (~25 MB) is lazy-loaded on first use from ``model_dir``.
    If the model is absent it is downloaded from HuggingFace on first call.

    Privacy invariants:
    - Embeddings never leave this process.
    - The voiceprint file is Fernet-encrypted with ``JARVIS_MASTER_KEY``.
    - No embedding values are logged.
    """

    def __init__(
        self,
        model_dir: Path,
        voiceprint_path: Path,
        master_key: str,
        threshold: float = 0.75,
    ) -> None:
        if not master_key:
            raise ValueError("JARVIS_MASTER_KEY must be set for speaker verification.")
        self._model_dir = model_dir
        self._voiceprint_path = voiceprint_path
        self._master_key = master_key
        self._threshold = threshold
        self._model: Any = None
        self._consecutive_failures_count: int = 0

    # ── model loading ─────────────────────────────────────────────────────────

    def _get_model(self) -> Any:
        if self._model is None:
            from speechbrain.inference.speaker import EncoderClassifier

            log.info("Loading SpeechBrain ECAPA-TDNN from %s", self._model_dir)
            self._model = EncoderClassifier.from_hparams(
                source=_SPEECHBRAIN_SOURCE,
                savedir=str(self._model_dir),
            )
        return self._model

    # ── audio helpers ─────────────────────────────────────────────────────────

    def _load_audio(self, audio: bytes) -> Any:
        """Load WAV bytes → float32 torch tensor, resampled to 16 kHz."""
        import torchaudio
        import torchaudio.functional as taf

        signal, sr = torchaudio.load(io.BytesIO(audio))
        if sr != _TARGET_SR:
            signal = taf.resample(signal, sr, _TARGET_SR)
        return signal

    def _compute_embedding(self, audio: bytes) -> np.ndarray:
        """Return a 1-D float32 ECAPA-TDNN embedding for *audio*."""
        import torch

        model = self._get_model()
        signal = self._load_audio(audio)
        with torch.no_grad():
            emb = model.encode_batch(signal)
        return np.array(emb.squeeze().cpu().numpy(), dtype=np.float32)

    # ── sync implementations ──────────────────────────────────────────────────

    def _enroll_sync(self, audio: bytes) -> None:
        embedding = self._compute_embedding(audio)
        save_voiceprint(embedding, self._voiceprint_path, self._master_key)
        log.info("Voiceprint enrolled and stored at %s", self._voiceprint_path)

    def _verify_sync(self, audio: bytes) -> VerificationResult:
        if not self._voiceprint_path.exists():
            raise RuntimeError("No voiceprint enrolled. Run enroll() first.")

        embedding = self._compute_embedding(audio)
        stored = load_voiceprint(self._voiceprint_path, self._master_key)

        norm_e = np.linalg.norm(embedding)
        norm_s = np.linalg.norm(stored)
        score = float(np.dot(embedding, stored) / (norm_e * norm_s + 1e-8))
        # Clamp to [0, 1] — cosine similarity can theoretically go negative.
        score = max(0.0, min(1.0, score))

        accepted = score >= self._threshold
        if accepted:
            self._consecutive_failures_count = 0
        else:
            self._consecutive_failures_count += 1
            log.debug(
                "Speaker verification failed (score=%.3f, consecutive=%d)",
                score,
                self._consecutive_failures_count,
            )

        return VerificationResult(accepted=accepted, score=score, threshold=self._threshold)

    # ── SpeakerVerifier interface ─────────────────────────────────────────────

    async def enroll(self, audio: bytes) -> None:
        await asyncio.to_thread(self._enroll_sync, audio)

    async def verify(self, audio: bytes) -> VerificationResult:
        return await asyncio.to_thread(self._verify_sync, audio)

    @property
    def is_enrolled(self) -> bool:
        return self._voiceprint_path.exists()

    @property
    def is_available(self) -> bool:
        try:
            import speechbrain  # noqa: F401

            return True
        except ImportError:
            return False

    @property
    def consecutive_failures(self) -> int:
        return self._consecutive_failures_count
