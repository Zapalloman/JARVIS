"""Field-level encryption for sensitive memory at rest.

We never store plaintext for high-sensitivity content (turn bodies, fact values,
biometric embeddings). Encryption uses Fernet (AES-128-CBC + HMAC-SHA256), with
a per-deployment key derived from `JARVIS_MASTER_KEY` via PBKDF2-HMAC-SHA256.

Derivation rationale: PBKDF2 is overkill if the master key is already 384 bits
of urlsafe entropy (the recommended generator), but it normalises any user-
supplied passphrase into a valid 32-byte Fernet key and protects against the
pathological case of someone setting `JARVIS_MASTER_KEY=changeme`.
"""

from __future__ import annotations

import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

# Fixed project salt: this is not secret. The master key carries the entropy;
# the salt's only job is to domain-separate Jarvis's KDF from any other use of
# the same passphrase the user might have. Changing this value invalidates all
# previously encrypted data.
_PROJECT_SALT = b"jarvis-memory-fernet-v1"
_PBKDF2_ITERATIONS = 200_000


def derive_fernet_key(master_key: str) -> bytes:
    """Derive a 32-byte urlsafe-base64-encoded Fernet key from the master key."""
    if not master_key:
        raise ValueError("JARVIS_MASTER_KEY is empty; refusing to derive a key.")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_PROJECT_SALT,
        iterations=_PBKDF2_ITERATIONS,
    )
    raw = kdf.derive(master_key.encode("utf-8"))
    return base64.urlsafe_b64encode(raw)


class MemoryCipher:
    """Encrypt/decrypt strings for storage in the memory DB."""

    def __init__(self, master_key: str) -> None:
        self._fernet = Fernet(derive_fernet_key(master_key))

    @classmethod
    def from_key_bytes(cls, key: bytes) -> MemoryCipher:
        """Construct from an already-derived Fernet key (tests)."""
        inst = cls.__new__(cls)
        inst._fernet = Fernet(key)
        return inst

    def encrypt(self, plaintext: str) -> str:
        """Encrypt UTF-8 text → urlsafe base64 token (str)."""
        token = self._fernet.encrypt(plaintext.encode("utf-8"))
        return token.decode("ascii")

    def decrypt(self, token: str) -> str:
        """Decrypt token produced by `encrypt`. Raises on tampering / wrong key."""
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except InvalidToken as e:
            raise ValueError("ciphertext failed authentication") from e
