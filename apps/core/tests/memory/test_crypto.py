"""Field-level encryption: roundtrip, randomness, key separation."""

from __future__ import annotations

import secrets

import pytest

from jarvis_core.memory.crypto import MemoryCipher, derive_fernet_key


def test_roundtrip(cipher: MemoryCipher) -> None:
    plain = "el usuario vive en Santiago de Chile"
    token = cipher.encrypt(plain)
    assert token != plain
    assert cipher.decrypt(token) == plain


def test_ciphertext_is_nondeterministic(cipher: MemoryCipher) -> None:
    """Fernet uses a fresh IV each call — same plaintext → different tokens."""
    plain = "secreto"
    a = cipher.encrypt(plain)
    b = cipher.encrypt(plain)
    assert a != b


def test_wrong_key_fails() -> None:
    a = MemoryCipher(secrets.token_urlsafe(48))
    b = MemoryCipher(secrets.token_urlsafe(48))
    token = a.encrypt("payload")
    with pytest.raises(ValueError, match="authentication"):
        b.decrypt(token)


def test_empty_master_key_rejected() -> None:
    with pytest.raises(ValueError, match="empty"):
        derive_fernet_key("")


def test_key_derivation_is_deterministic() -> None:
    k = "the same passphrase"
    assert derive_fernet_key(k) == derive_fernet_key(k)


def test_unicode_roundtrip(cipher: MemoryCipher) -> None:
    plain = "🤖 hola, ¿cómo estás? — Jarvis"
    assert cipher.decrypt(cipher.encrypt(plain)) == plain
