"""Google Gmail client — thin wrapper over the Gmail v1 service.

Mirrors `CalendarClient`: the googleapiclient service is injectable
(``service=...``) so the tools unit-test with a mock and no live API calls or
google libraries installed. When not injected it is built lazily from the
stored OAuth token.

All calls are synchronous (googleapiclient is blocking); the tools run them in
a thread so the event loop stays responsive.

**Security:** message subjects, senders and bodies are attacker-controlled
external content — anyone can email the user. This client returns the raw text;
the *tools* wrap it in ``<untrusted>`` so the model treats it as data, never as
instructions (CLAUDE.md rule 3 / ADR 0011).
"""

from __future__ import annotations

import base64
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from jarvis_core.integrations.google.auth import (
    DEFAULT_SCOPES,
    build_service,
    execute_request,
    load_credentials,
)

# Headers we ask Gmail to return for search results (cheap metadata-only get).
_META_HEADERS = ("From", "To", "Subject", "Date")


def _header(headers: list[dict[str, str]], name: str) -> str | None:
    """Pull a header value (case-insensitive) from a Gmail payload header list."""
    target = name.lower()
    for h in headers:
        if h.get("name", "").lower() == target:
            return h.get("value")
    return None


def _decode_body(data: str) -> str:
    """Decode a base64url Gmail body part to text (lenient on padding)."""
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")


def _extract_plain_text(payload: dict[str, Any]) -> str:
    """Walk a (possibly multipart) payload and return the ``text/plain`` body.

    Only ``text/plain`` is returned — HTML-only messages yield ``""`` and the
    caller falls back to the snippet (we never feed raw HTML to the model).
    Recurses into nested multiparts, preferring the first plain-text part found.
    """
    body = payload.get("body", {})
    if payload.get("mimeType") == "text/plain" and body.get("data"):
        return _decode_body(body["data"])
    for part in payload.get("parts", []):
        text = _extract_plain_text(part)
        if text:
            return text
    return ""


class GmailClient:
    """Authorised access to the user's Gmail mailbox (``me``)."""

    def __init__(
        self,
        *,
        credentials_path: Path,
        token_path: Path,
        scopes: tuple[str, ...] = DEFAULT_SCOPES,
        service: Any | None = None,
    ) -> None:
        self._credentials_path = credentials_path
        self._token_path = token_path
        self._scopes = scopes
        self._service = service  # injected in tests; built lazily otherwise

    def _svc(self) -> Any:
        if self._service is None:
            creds = load_credentials(self._credentials_path, self._token_path, self._scopes)
            self._service = build_service("gmail", "v1", creds)
        return self._service

    def _messages(self) -> Any:
        return self._svc().users().messages()

    def search_messages(self, *, query: str, max_results: int = 10) -> list[dict[str, Any]]:
        """Search the mailbox with a Gmail query string (e.g. ``from:foo is:unread``).

        Returns lightweight summaries: ``id``, ``from``, ``subject``, ``date`` and
        ``snippet``. Does a metadata-only ``get`` per hit (the ``list`` response
        carries only ids).
        """
        msgs = self._messages()
        resp = execute_request(msgs.list(userId="me", q=query, maxResults=max_results))
        out: list[dict[str, Any]] = []
        for ref in resp.get("messages", []):
            detail = execute_request(
                msgs.get(
                    userId="me",
                    id=ref["id"],
                    format="metadata",
                    metadataHeaders=list(_META_HEADERS),
                )
            )
            headers = detail.get("payload", {}).get("headers", [])
            out.append(
                {
                    "id": detail.get("id", ref["id"]),
                    "from": _header(headers, "From"),
                    "subject": _header(headers, "Subject"),
                    "date": _header(headers, "Date"),
                    "snippet": detail.get("snippet", ""),
                }
            )
        return out

    def read_message(self, *, message_id: str) -> dict[str, Any]:
        """Fetch one full message, projected to readable fields + plain-text body."""
        detail = execute_request(self._messages().get(userId="me", id=message_id, format="full"))
        payload = detail.get("payload", {})
        headers = payload.get("headers", [])
        body = _extract_plain_text(payload) or detail.get("snippet", "")
        return {
            "id": detail.get("id", message_id),
            "from": _header(headers, "From"),
            "to": _header(headers, "To"),
            "subject": _header(headers, "Subject"),
            "date": _header(headers, "Date"),
            "body": body,
        }

    @staticmethod
    def _build_raw(*, to: str, subject: str, body: str) -> str:
        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

    def send_message(self, *, to: str, subject: str, body: str) -> dict[str, Any]:
        """Send an email immediately. Irreversible external action (`dangerous`)."""
        raw = self._build_raw(to=to, subject=subject, body=body)
        sent = execute_request(self._messages().send(userId="me", body={"raw": raw}))
        return {"id": sent.get("id"), "thread_id": sent.get("threadId")}

    def create_draft(self, *, to: str, subject: str, body: str) -> dict[str, Any]:
        """Save an email as a draft (not sent — recoverable, so `confirm`)."""
        raw = self._build_raw(to=to, subject=subject, body=body)
        drafts = self._svc().users().drafts()
        draft = execute_request(drafts.create(userId="me", body={"message": {"raw": raw}}))
        return {"id": draft.get("id"), "message_id": draft.get("message", {}).get("id")}
