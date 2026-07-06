"""Tests for the ephemeral media cache + endpoint (Phase 4.2.3)."""

from __future__ import annotations

import time
from unittest.mock import patch

from fastapi.testclient import TestClient

from jarvis_core.gateway.media import MediaCache

# ── MediaCache ──────────────────────────────────────────────────────────


def test_put_get_roundtrip() -> None:
    cache = MediaCache()
    media_id = cache.put(b"jpegbytes", "image/jpeg")
    assert cache.get(media_id) == (b"jpegbytes", "image/jpeg")


def test_get_unknown_id_returns_none() -> None:
    assert MediaCache().get("nope") is None


def test_ids_are_unguessable_and_unique() -> None:
    cache = MediaCache()
    ids = {cache.put(b"x", "image/png") for _ in range(5)}
    assert len(ids) == 5
    assert all(len(i) > 16 for i in ids)


def test_lru_cap_evicts_oldest() -> None:
    cache = MediaCache(max_items=2)
    first = cache.put(b"1", "image/png")
    second = cache.put(b"2", "image/png")
    third = cache.put(b"3", "image/png")
    assert cache.get(first) is None
    assert cache.get(second) is not None
    assert cache.get(third) is not None


def test_ttl_expires_entries() -> None:
    cache = MediaCache(ttl_seconds=10)
    media_id = cache.put(b"x", "image/png")
    real_monotonic = time.monotonic
    with patch("jarvis_core.gateway.media.time.monotonic", lambda: real_monotonic() + 11):
        assert cache.get(media_id) is None


# ── GET /v1/media/{id} (paired devices only, like STT/TTS) ──────────────


def test_media_requires_token(anon_client: TestClient) -> None:
    assert anon_client.get("/v1/media/whatever").status_code == 401


def test_media_serves_cached_blob(client: TestClient) -> None:
    cache: MediaCache = client.app.state.media_cache
    media_id = cache.put(b"fake-jpeg", "image/jpeg")
    resp = client.get(f"/v1/media/{media_id}")
    assert resp.status_code == 200
    assert resp.content == b"fake-jpeg"
    assert resp.headers["content-type"] == "image/jpeg"
    assert resp.headers["cache-control"] == "private, no-store"


def test_media_unknown_id_404(client: TestClient) -> None:
    assert client.get("/v1/media/unknown-id").status_code == 404
