"""Ephemeral media served to paired devices (Phase 4.2.3).

Browser-action screenshots let the owner supervise remotely: after a turn
that drove the browser, the gateway captures what Jarvis saw and pushes an
``attachment`` event whose ``path`` points here. The bytes live only in this
in-memory cache (never on disk — they can show mail, banking, anything; D4),
expire after a short TTL, and are served exclusively to paired devices
(``require_device``, same gate as STT/TTS).
"""

from __future__ import annotations

import secrets
import time
from collections import OrderedDict

from fastapi import APIRouter, HTTPException, Request, Response

router = APIRouter(tags=["media"])

_MAX_ITEMS = 16
_TTL_SECONDS = 600.0


class MediaCache:
    """Tiny in-memory id → (bytes, mime) store with LRU cap + TTL expiry."""

    def __init__(self, max_items: int = _MAX_ITEMS, ttl_seconds: float = _TTL_SECONDS) -> None:
        self._items: OrderedDict[str, tuple[bytes, str, float]] = OrderedDict()
        self._max_items = max_items
        self._ttl = ttl_seconds

    def put(self, data: bytes, mime: str) -> str:
        """Store a blob and return its unguessable id."""
        media_id = secrets.token_urlsafe(16)
        self._items[media_id] = (data, mime, time.monotonic())
        while len(self._items) > self._max_items:
            self._items.popitem(last=False)
        return media_id

    def get(self, media_id: str) -> tuple[bytes, str] | None:
        entry = self._items.get(media_id)
        if entry is None:
            return None
        data, mime, stored_at = entry
        if time.monotonic() - stored_at > self._ttl:
            del self._items[media_id]
            return None
        return data, mime


@router.get("/v1/media/{media_id}")
async def get_media(media_id: str, request: Request) -> Response:
    """Serve a cached blob. 404 covers unknown and expired ids alike."""
    cache: MediaCache = request.app.state.media_cache
    found = cache.get(media_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Unknown or expired media id.")
    data, mime = found
    # Ephemeral + private: the id dies with the TTL, don't let proxies keep it.
    return Response(content=data, media_type=mime, headers={"Cache-Control": "private, no-store"})
