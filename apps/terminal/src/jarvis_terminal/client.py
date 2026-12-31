"""Async WebSocket client of the Jarvis core ``/v1/chat`` endpoint.

The bearer token travels only in the ``Authorization`` header: never in the
URL, never in logs, never in exception messages.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from .events import Event, parse_event


class AuthRejected(Exception):  # noqa: N818 - name required by the public interface
    """The core refused the bearer token (HTTP 401/403 or close code 1008)."""


class CoreClient:
    """Thin, reconnecting-agnostic client of one core WebSocket connection."""

    def __init__(self, base_url: str, token: str) -> None:
        self._base_url = base_url
        self._token = token
        self._ws: ClientConnection | None = None

    @property
    def url(self) -> str:
        """WebSocket endpoint URL (contains no credentials or token)."""
        parts = urlsplit(self._base_url)
        scheme = {"http": "ws", "https": "wss"}.get(parts.scheme, parts.scheme)
        path = parts.path.rstrip("/") + "/v1/chat"
        return urlunsplit((scheme, parts.netloc, path, "", ""))

    async def connect(self) -> None:
        try:
            self._ws = await connect(
                self.url,
                additional_headers={"Authorization": f"Bearer {self._token}"},
                proxy=None,
            )
        except InvalidStatus as exc:
            status = exc.response.status_code
            if status in (401, 403):
                raise AuthRejected("the core rejected the token") from None
            raise

    async def close(self) -> None:
        ws = self._ws
        self._ws = None
        if ws is not None:
            with contextlib.suppress(Exception):
                await ws.close()

    async def _send(self, payload: dict[str, Any]) -> None:
        ws = self._ws
        if ws is None:
            raise ConnectionError("not connected to the core")
        try:
            await ws.send(json.dumps(payload))
        except ConnectionClosed as exc:
            _raise_if_auth_closed(exc)
            raise

    async def send_chat(
        self,
        text: str,
        *,
        session_id: str | None = None,
        language: str | None = None,
    ) -> None:
        await self._send(
            {
                "type": "chat",
                "text": text,
                "session_id": session_id,
                "language": language,
                "mood": True,
            }
        )

    async def confirm(self, request_id: str, approved: bool) -> None:
        await self._send(
            {
                "type": "confirm_response",
                "id": request_id,
                "approved": approved,
            }
        )

    async def events(self) -> AsyncIterator[Event]:
        ws = self._ws
        if ws is None:
            return
        try:
            async for raw in ws:
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8", errors="replace")
                event = parse_event(raw)
                if event is not None:
                    yield event
        except ConnectionClosed as exc:
            _raise_if_auth_closed(exc)
            return


def _raise_if_auth_closed(exc: ConnectionClosed) -> None:
    if exc.rcvd is not None and exc.rcvd.code == 1008:
        raise AuthRejected("the core rejected the token") from None
