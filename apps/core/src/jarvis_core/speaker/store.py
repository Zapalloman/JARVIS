"""Encrypted voiceprint storage.

Voiceprints are the most sensitive data in Jarvis (biometric, ADR 0004).
This module handles serialize → encrypt → disk and the reverse path.
The same Fernet key derivation as the memory module is used so a single
JARVIS_MASTER_KEY protects all at-rest data.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from cryptography.fernet import Fernet, InvalidToken

from jarvis_core.memory.crypto import derive_fernet_key

_EMBEDDING_DTYPE = np.float32


def save_voiceprint(embedding: np.ndarray, path: Path, master_key: str) -> None:
    """Encrypt *embedding* with *master_key* and write to *path*.

    The file is created (or overwritten) atomically via a temp-then-rename.
    Parent directories are created if they do not exist.

    Args:
        embedding: 1-D float32 numpy array (e.g. 192-dim ECAPA-TDNN vector).
        path: Destination path (conventionally ``data/voiceprint.enc``).
        master_key: ``JARVIS_MASTER_KEY`` value.

    Raises:
        ValueError: If *master_key* is empty.
    """
    fernet = Fernet(derive_fernet_key(master_key))
    raw = embedding.astype(_EMBEDDING_DTYPE).tobytes()
    encrypted = fernet.encrypt(raw)

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".enc.tmp")
    tmp.write_bytes(encrypted)
    tmp.replace(path)


def load_voiceprint(path: Path, master_key: str) -> np.ndarray:
    """Decrypt and return the stored voiceprint embedding.

    Args:
        path: Path to the encrypted voiceprint file.
        master_key: ``JARVIS_MASTER_KEY`` value.

    Returns:
        1-D float32 numpy array.

    Raises:
        FileNotFoundError: If *path* does not exist.
        ValueError: If decryption fails (wrong key or tampered file).
    """
    fernet = Fernet(derive_fernet_key(master_key))
    try:
        raw = fernet.decrypt(path.read_bytes())
    except InvalidToken as exc:
        raise ValueError("voiceprint decryption failed — wrong key or corrupted file") from exc
    return np.frombuffer(raw, dtype=_EMBEDDING_DTYPE).copy()
