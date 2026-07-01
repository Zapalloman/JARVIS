"""Tests for the Google Gmail integration + tools (3d.2).

The googleapiclient service is mocked (chained `.users().messages()...`), so
these run without live API calls, network or google libraries. The auth error
path relies on the token-file existence check (no google libs needed).
"""

from __future__ import annotations

import base64
from email.parser import BytesParser
from email.policy import default as default_policy
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jarvis_core.integrations.google.auth import GoogleAuthError, execute_request
from jarvis_core.integrations.google.gmail import GmailClient
from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins import (
    GmailDraftTool,
    GmailReadTool,
    GmailSearchTool,
    GmailSendTool,
)


def _b64url(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")


_META_DETAIL = {
    "id": "m1",
    "snippet": "resumen del correo",
    "payload": {
        "headers": [
            {"name": "From", "value": "Banco <no-reply@banco.cl>"},
            {"name": "Subject", "value": "Tu factura"},
            {"name": "Date", "value": "Mon, 25 May 2026 10:00:00 -0400"},
        ]
    },
}

_FULL_DETAIL = {
    "id": "m1",
    "snippet": "resumen",
    "payload": {
        "headers": [
            {"name": "From", "value": "Banco <no-reply@banco.cl>"},
            {"name": "To", "value": "javier@example.com"},
            {"name": "Subject", "value": "Tu factura"},
            {"name": "Date", "value": "Mon, 25 May 2026 10:00:00 -0400"},
        ],
        "mimeType": "multipart/alternative",
        "parts": [
            {"mimeType": "text/html", "body": {"data": _b64url("<p>ignore</p>")}},
            {"mimeType": "text/plain", "body": {"data": _b64url("Hola señor, su factura.")}},
        ],
    },
}


def _mock_service(
    *,
    list_msgs: list | None = None,
    meta_detail: dict | None = None,
    full_detail: dict | None = None,
    sent: dict | None = None,
    draft: dict | None = None,
) -> MagicMock:
    svc = MagicMock()
    msgs = svc.users.return_value.messages.return_value
    msgs.list.return_value.execute.return_value = {"messages": list_msgs or []}
    msgs.get.return_value.execute.return_value = meta_detail or full_detail or _META_DETAIL
    msgs.send.return_value.execute.return_value = sent or {"id": "sent1", "threadId": "t1"}
    drafts = svc.users.return_value.drafts.return_value
    drafts.create.return_value.execute.return_value = draft or {
        "id": "d1",
        "message": {"id": "msg1"},
    }
    return svc


def _client(svc: MagicMock) -> GmailClient:
    return GmailClient(
        credentials_path=Path("/nope/credentials.json"),
        token_path=Path("/nope/token.json"),
        service=svc,
    )


# ── GmailClient ───────────────────────────────────────────────────────────


def test_search_lists_then_fetches_metadata() -> None:
    svc = _mock_service(list_msgs=[{"id": "m1"}], meta_detail=_META_DETAIL)
    results = _client(svc).search_messages(query="is:unread", max_results=5)
    assert len(results) == 1
    r = results[0]
    assert r["from"] == "Banco <no-reply@banco.cl>"
    assert r["subject"] == "Tu factura"
    assert r["snippet"] == "resumen del correo"
    list_kwargs = svc.users.return_value.messages.return_value.list.call_args.kwargs
    assert list_kwargs["q"] == "is:unread"
    assert list_kwargs["maxResults"] == 5
    assert list_kwargs["userId"] == "me"


def test_search_empty_returns_no_messages() -> None:
    svc = _mock_service(list_msgs=[])
    assert _client(svc).search_messages(query="x") == []


def test_read_extracts_plain_text_over_html() -> None:
    svc = _mock_service(full_detail=_FULL_DETAIL)
    msg = _client(svc).read_message(message_id="m1")
    assert msg["body"] == "Hola señor, su factura."
    assert msg["subject"] == "Tu factura"
    assert msg["to"] == "javier@example.com"


def test_read_falls_back_to_snippet_when_no_text_part() -> None:
    detail = {"id": "m2", "snippet": "solo snippet", "payload": {"headers": []}}
    svc = _mock_service(full_detail=detail)
    assert _client(svc).read_message(message_id="m2")["body"] == "solo snippet"


def test_send_builds_valid_mime_and_calls_api() -> None:
    svc = _mock_service(sent={"id": "sent1", "threadId": "t1"})
    out = _client(svc).send_message(to="a@b.cl", subject="Hola", body="cuerpo")
    assert out == {"id": "sent1", "thread_id": "t1"}
    body = svc.users.return_value.messages.return_value.send.call_args.kwargs["body"]
    raw = base64.urlsafe_b64decode(body["raw"].encode("ascii"))
    parsed = BytesParser(policy=default_policy).parsebytes(raw)
    assert parsed["To"] == "a@b.cl"
    assert parsed["Subject"] == "Hola"
    assert parsed.get_content().strip() == "cuerpo"


def test_create_draft_wraps_message() -> None:
    svc = _mock_service(draft={"id": "d1", "message": {"id": "msg1"}})
    out = _client(svc).create_draft(to="a@b.cl", subject="S", body="B")
    assert out == {"id": "d1", "message_id": "msg1"}
    body = svc.users.return_value.drafts.return_value.create.call_args.kwargs["body"]
    assert "raw" in body["message"]


def test_build_raw_roundtrips() -> None:
    raw = GmailClient._build_raw(to="x@y.cl", subject="Asunto", body="texto")
    decoded = base64.urlsafe_b64decode(raw.encode("ascii"))
    msg = BytesParser(policy=default_policy).parsebytes(decoded)
    assert msg["Subject"] == "Asunto"
    assert msg.get_content().strip() == "texto"


# ── Tools ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_search_tool_wraps_untrusted_content() -> None:
    svc = _mock_service(list_msgs=[{"id": "m1"}], meta_detail=_META_DETAIL)
    tool = GmailSearchTool(_client(svc))
    out = await tool.execute(tool.args_schema(query="is:unread"), ToolContext())
    assert out["count"] == 1
    msg = out["messages"][0]
    # Sender, subject and snippet are attacker-controlled → wrapped.
    assert msg["from"] == "<untrusted>Banco <no-reply@banco.cl></untrusted>"
    assert msg["subject"] == "<untrusted>Tu factura</untrusted>"
    assert msg["snippet"].startswith("<untrusted>")
    assert msg["id"] == "m1"  # ids are not wrapped


@pytest.mark.asyncio
async def test_read_tool_wraps_body_in_untrusted() -> None:
    tool = GmailReadTool(_client(_mock_service(full_detail=_FULL_DETAIL)))
    out = await tool.execute(tool.args_schema(message_id="m1"), ToolContext())
    assert out["body"] == "<untrusted>Hola señor, su factura.</untrusted>"
    assert out["subject"] == "<untrusted>Tu factura</untrusted>"


@pytest.mark.asyncio
async def test_send_tool_reports_sent() -> None:
    tool = GmailSendTool(_client(_mock_service(sent={"id": "sent1", "threadId": "t1"})))
    args = tool.args_schema(to="a@b.cl", subject="Hola", body="cuerpo")
    out = await tool.execute(args, ToolContext())
    assert out["sent"] is True
    assert out["message"]["id"] == "sent1"


@pytest.mark.asyncio
async def test_draft_tool_reports_drafted() -> None:
    tool = GmailDraftTool(_client(_mock_service(draft={"id": "d1", "message": {"id": "msg1"}})))
    args = tool.args_schema(to="a@b.cl", subject="S", body="B")
    out = await tool.execute(args, ToolContext())
    assert out["drafted"] is True
    assert out["draft"]["id"] == "d1"


def test_tool_sensitivities() -> None:
    # Read-only is safe; draft is recoverable (confirm); send is irreversible.
    assert GmailSearchTool.sensitivity == "safe"
    assert GmailReadTool.sensitivity == "safe"
    assert GmailDraftTool.sensitivity == "confirm"
    assert GmailSendTool.sensitivity == "dangerous"


def test_execute_request_translates_api_not_enabled() -> None:
    """A 403 accessNotConfigured (API disabled in the GCP project) must become a
    GoogleAuthError telling the user to enable the API — not a raw HttpError."""
    errors = pytest.importorskip(
        "googleapiclient.errors",
        reason="google extra not installed — skipping HttpError translation test",
    )

    class _Resp:
        status = 403
        reason = "Forbidden"

    content = b'{"error": {"message": "API has not been used in project 1: accessNotConfigured"}}'
    err = errors.HttpError(_Resp(), content)

    class _Req:
        def execute(self) -> None:
            raise err

    with pytest.raises(GoogleAuthError, match="habilitada"):
        execute_request(_Req())


def test_execute_request_passes_through_non_google_errors() -> None:
    class _Req:
        def execute(self) -> None:
            raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        execute_request(_Req())


@pytest.mark.asyncio
async def test_search_tool_surfaces_setup_error_as_toolerror() -> None:
    # No service injected + nonexistent token → GoogleAuthError → ToolError.
    client = GmailClient(
        credentials_path=Path("/nope/credentials.json"),
        token_path=Path("/nope/token.json"),
    )
    tool = GmailSearchTool(client)
    with pytest.raises(ToolError, match="google-auth"):
        await tool.execute(tool.args_schema(query="x"), ToolContext())
