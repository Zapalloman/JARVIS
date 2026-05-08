"""Tests for Phase 2.4 — Speaker verification.

All SpeechBrain / torch / torchaudio calls are mocked — no model download needed.
The store module uses real Fernet crypto (cryptography is already a core dep).
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from jarvis_core.speaker.base import SpeakerVerifier, VerificationResult
from jarvis_core.speaker.store import load_voiceprint, save_voiceprint

# ── helpers ───────────────────────────────────────────────────────────────────

_MASTER_KEY = "test-master-key-jarvis-2026"
_DIM = 192  # ECAPA-TDNN embedding dimension
_FAKE_AUDIO = b"RIFF" + b"\x00" * 100


def _unit_embedding(dim: int = _DIM) -> np.ndarray:
    v = np.ones(dim, dtype=np.float32)
    return v / np.linalg.norm(v)


def _make_verifier(tmp_path: Path, threshold: float = 0.75) -> SpeechBrainVerifier:  # type: ignore[name-defined]  # noqa: F821
    from jarvis_core.speaker.speechbrain import SpeechBrainVerifier

    return SpeechBrainVerifier(
        model_dir=tmp_path / "models",
        voiceprint_path=tmp_path / "voiceprint.enc",
        master_key=_MASTER_KEY,
        threshold=threshold,
    )


# ── SpeakerVerifier ABC ───────────────────────────────────────────────────────


def test_speaker_verifier_is_abstract() -> None:
    with pytest.raises(TypeError):
        SpeakerVerifier()  # type: ignore[abstract]


# ── VerificationResult model ──────────────────────────────────────────────────


def test_verification_result_accepted() -> None:
    r = VerificationResult(accepted=True, score=0.9, threshold=0.75)
    assert r.accepted is True
    assert r.score == pytest.approx(0.9)
    assert r.threshold == pytest.approx(0.75)


def test_verification_result_rejected() -> None:
    r = VerificationResult(accepted=False, score=0.3, threshold=0.75)
    assert r.accepted is False


# ── store — save/load round-trip ──────────────────────────────────────────────


def test_store_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "vp.enc"
    emb = _unit_embedding()
    save_voiceprint(emb, path, _MASTER_KEY)
    loaded = load_voiceprint(path, _MASTER_KEY)
    np.testing.assert_array_almost_equal(emb, loaded)


def test_store_creates_parent_dirs(tmp_path: Path) -> None:
    path = tmp_path / "deep" / "nested" / "vp.enc"
    save_voiceprint(_unit_embedding(), path, _MASTER_KEY)
    assert path.exists()


def test_store_file_is_encrypted(tmp_path: Path) -> None:
    path = tmp_path / "vp.enc"
    emb = np.zeros(_DIM, dtype=np.float32)
    save_voiceprint(emb, path, _MASTER_KEY)
    raw = path.read_bytes()
    # Encrypted bytes must not start with the raw float32 zero bytes
    assert raw[:8] != b"\x00" * 8


def test_store_wrong_key_raises(tmp_path: Path) -> None:
    path = tmp_path / "vp.enc"
    save_voiceprint(_unit_embedding(), path, _MASTER_KEY)
    with pytest.raises(ValueError, match="decryption failed"):
        load_voiceprint(path, "wrong-key")


def test_store_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_voiceprint(tmp_path / "nonexistent.enc", _MASTER_KEY)


def test_store_overwrite_updates_embedding(tmp_path: Path) -> None:
    path = tmp_path / "vp.enc"
    emb1 = np.ones(_DIM, dtype=np.float32)
    emb2 = np.zeros(_DIM, dtype=np.float32)
    save_voiceprint(emb1, path, _MASTER_KEY)
    save_voiceprint(emb2, path, _MASTER_KEY)
    loaded = load_voiceprint(path, _MASTER_KEY)
    np.testing.assert_array_equal(loaded, emb2)


# ── SpeechBrainVerifier — construction ───────────────────────────────────────


def test_constructor_raises_on_empty_master_key(tmp_path: Path) -> None:
    from jarvis_core.speaker.speechbrain import SpeechBrainVerifier

    with pytest.raises(ValueError, match="JARVIS_MASTER_KEY"):
        SpeechBrainVerifier(
            model_dir=tmp_path,
            voiceprint_path=tmp_path / "vp.enc",
            master_key="",
        )


def test_model_not_loaded_at_construction(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path)
    assert verifier._model is None


# ── SpeechBrainVerifier — enroll ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_enroll_stores_voiceprint(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path)
    mock_emb = _unit_embedding()

    with patch.object(verifier, "_compute_embedding", return_value=mock_emb):
        await verifier.enroll(_FAKE_AUDIO)

    assert verifier.is_enrolled
    loaded = load_voiceprint(verifier._voiceprint_path, _MASTER_KEY)
    np.testing.assert_array_almost_equal(mock_emb, loaded)


@pytest.mark.asyncio
async def test_enroll_overwrites_existing_voiceprint(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path)
    emb1 = np.ones(_DIM, dtype=np.float32) * 0.5
    emb2 = np.ones(_DIM, dtype=np.float32) * 0.9

    with patch.object(verifier, "_compute_embedding", return_value=emb1):
        await verifier.enroll(_FAKE_AUDIO)
    with patch.object(verifier, "_compute_embedding", return_value=emb2):
        await verifier.enroll(_FAKE_AUDIO)

    loaded = load_voiceprint(verifier._voiceprint_path, _MASTER_KEY)
    np.testing.assert_array_equal(loaded, emb2.astype(np.float32))


# ── SpeechBrainVerifier — verify ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_verify_accepts_same_embedding(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path, threshold=0.75)
    emb = _unit_embedding()
    save_voiceprint(emb, verifier._voiceprint_path, _MASTER_KEY)

    with patch.object(verifier, "_compute_embedding", return_value=emb):
        result = await verifier.verify(_FAKE_AUDIO)

    assert result.accepted is True
    assert result.score == pytest.approx(1.0, abs=1e-5)


@pytest.mark.asyncio
async def test_verify_rejects_orthogonal_embedding(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path, threshold=0.75)
    emb_stored = np.zeros(_DIM, dtype=np.float32)
    emb_stored[0] = 1.0
    emb_incoming = np.zeros(_DIM, dtype=np.float32)
    emb_incoming[1] = 1.0  # orthogonal → cosine = 0

    save_voiceprint(emb_stored, verifier._voiceprint_path, _MASTER_KEY)

    with patch.object(verifier, "_compute_embedding", return_value=emb_incoming):
        result = await verifier.verify(_FAKE_AUDIO)

    assert result.accepted is False
    assert result.score == pytest.approx(0.0, abs=1e-5)


@pytest.mark.asyncio
async def test_verify_raises_when_not_enrolled(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path)
    with pytest.raises(RuntimeError, match="No voiceprint enrolled"):
        await verifier.verify(_FAKE_AUDIO)


# ── SpeechBrainVerifier — consecutive_failures ───────────────────────────────


@pytest.mark.asyncio
async def test_consecutive_failures_increments_on_reject(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path, threshold=0.75)
    emb_stored = np.array([1.0] + [0.0] * (_DIM - 1), dtype=np.float32)
    emb_wrong = np.array([0.0, 1.0] + [0.0] * (_DIM - 2), dtype=np.float32)
    save_voiceprint(emb_stored, verifier._voiceprint_path, _MASTER_KEY)

    with patch.object(verifier, "_compute_embedding", return_value=emb_wrong):
        await verifier.verify(_FAKE_AUDIO)
        await verifier.verify(_FAKE_AUDIO)

    assert verifier.consecutive_failures == 2


@pytest.mark.asyncio
async def test_consecutive_failures_resets_on_accept(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path, threshold=0.75)
    emb = _unit_embedding()
    emb_wrong = np.zeros(_DIM, dtype=np.float32)
    emb_wrong[0] = 1.0
    save_voiceprint(emb, verifier._voiceprint_path, _MASTER_KEY)

    # Two failures...
    with patch.object(verifier, "_compute_embedding", return_value=emb_wrong):
        await verifier.verify(_FAKE_AUDIO)
        await verifier.verify(_FAKE_AUDIO)
    assert verifier.consecutive_failures == 2

    # ...then one success
    with patch.object(verifier, "_compute_embedding", return_value=emb):
        await verifier.verify(_FAKE_AUDIO)
    assert verifier.consecutive_failures == 0


# ── SpeechBrainVerifier — is_enrolled ────────────────────────────────────────


def test_is_enrolled_false_initially(tmp_path: Path) -> None:
    assert not _make_verifier(tmp_path).is_enrolled


def test_is_enrolled_true_after_enroll(tmp_path: Path) -> None:
    path = tmp_path / "voiceprint.enc"
    save_voiceprint(_unit_embedding(), path, _MASTER_KEY)
    from jarvis_core.speaker.speechbrain import SpeechBrainVerifier

    v = SpeechBrainVerifier(
        model_dir=tmp_path,
        voiceprint_path=path,
        master_key=_MASTER_KEY,
    )
    assert v.is_enrolled


# ── SpeechBrainVerifier — is_available ───────────────────────────────────────


def test_is_available_true_when_installed(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path)
    with patch.dict(sys.modules, {"speechbrain": MagicMock()}):
        assert verifier.is_available is True


def test_is_available_false_when_not_installed(tmp_path: Path) -> None:
    verifier = _make_verifier(tmp_path)
    saved = sys.modules.pop("speechbrain", None)
    try:
        with patch.dict(sys.modules, {"speechbrain": None}):
            assert verifier.is_available is False
    finally:
        if saved is not None:
            sys.modules["speechbrain"] = saved
