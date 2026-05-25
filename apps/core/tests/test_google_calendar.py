"""Tests for the Google Calendar integration + tools (3d.1).

The googleapiclient service is mocked (chained `.events().list().execute()`),
so these run without live API calls or network. Auth error paths are tested
without the google libraries by relying on the token-file existence check.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jarvis_core.integrations.google.auth import GoogleAuthError, load_credentials
from jarvis_core.integrations.google.calendar import CalendarClient
from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins import CalendarCreateEventTool, CalendarListEventsTool

_RAW_EVENT = {
    "id": "evt123",
    "summary": "Reunión con el equipo",
    "location": "Sala 2",
    "htmlLink": "https://calendar.google.com/evt123",
    "start": {"dateTime": "2026-05-25T15:00:00-04:00"},
    "end": {"dateTime": "2026-05-25T16:00:00-04:00"},
}


def _mock_service(*, list_items: list | None = None, created: dict | None = None) -> MagicMock:
    svc = MagicMock()
    events = svc.events.return_value
    events.list.return_value.execute.return_value = {"items": list_items or []}
    events.insert.return_value.execute.return_value = created or _RAW_EVENT
    return svc


def _client(svc: MagicMock) -> CalendarClient:
    return CalendarClient(
        credentials_path=Path("/nope/credentials.json"),
        token_path=Path("/nope/token.json"),
        service=svc,
    )


# ── CalendarClient ──────────────────────────────────────────────────────


def test_list_events_simplifies_and_orders() -> None:
    client = _client(_mock_service(list_items=[_RAW_EVENT]))
    events = client.list_events(max_results=5)
    assert len(events) == 1
    e = events[0]
    assert e["summary"] == "Reunión con el equipo"
    assert e["start"] == "2026-05-25T15:00:00-04:00"
    assert e["link"] == "https://calendar.google.com/evt123"


def test_list_events_passes_query_params() -> None:
    svc = _mock_service(list_items=[])
    _client(svc).list_events(max_results=3, time_min="2026-05-25T00:00:00Z")
    kwargs = svc.events.return_value.list.call_args.kwargs
    assert kwargs["maxResults"] == 3
    assert kwargs["timeMin"] == "2026-05-25T00:00:00Z"
    assert kwargs["singleEvents"] is True
    assert kwargs["orderBy"] == "startTime"


def test_create_event_builds_body_with_timezone() -> None:
    svc = _mock_service(created=_RAW_EVENT)
    _client(svc).create_event(
        summary="Dentista",
        start="2026-05-25T15:00:00",
        end="2026-05-25T16:00:00",
        description="control",
        timezone="America/Santiago",
    )
    body = svc.events.return_value.insert.call_args.kwargs["body"]
    assert body["summary"] == "Dentista"
    assert body["start"] == {"dateTime": "2026-05-25T15:00:00", "timeZone": "America/Santiago"}
    assert body["description"] == "control"


def test_create_event_omits_timezone_when_absent() -> None:
    svc = _mock_service()
    _client(svc).create_event(summary="x", start="2026-05-25T15:00:00", end="2026-05-25T16:00:00")
    body = svc.events.return_value.insert.call_args.kwargs["body"]
    assert body["start"] == {"dateTime": "2026-05-25T15:00:00"}
    assert "description" not in body


# ── Tools ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_list_tool_returns_events() -> None:
    tool = CalendarListEventsTool(_client(_mock_service(list_items=[_RAW_EVENT])))
    out = await tool.execute(tool.args_schema(max_results=10), ToolContext())
    assert out["count"] == 1
    assert out["events"][0]["summary"] == "Reunión con el equipo"


@pytest.mark.asyncio
async def test_create_tool_reports_created() -> None:
    tool = CalendarCreateEventTool(_client(_mock_service(created=_RAW_EVENT)))
    args = tool.args_schema(
        summary="Reunión con el equipo",
        start="2026-05-25T15:00:00",
        end="2026-05-25T16:00:00",
    )
    out = await tool.execute(args, ToolContext())
    assert out["created"] is True
    assert out["event"]["id"] == "evt123"


def test_tool_sensitivities() -> None:
    # Read-only is safe; creating an event mutates the user's calendar → confirm.
    assert CalendarListEventsTool.sensitivity == "safe"
    assert CalendarCreateEventTool.sensitivity == "confirm"


@pytest.mark.asyncio
async def test_list_tool_surfaces_setup_error_as_toolerror() -> None:
    # No service injected + nonexistent token → load_credentials raises
    # GoogleAuthError, which the tool must surface as a ToolError with the fix.
    client = CalendarClient(
        credentials_path=Path("/nope/credentials.json"),
        token_path=Path("/nope/token.json"),
    )
    tool = CalendarListEventsTool(client)
    with pytest.raises(ToolError, match="google-auth"):
        await tool.execute(tool.args_schema(), ToolContext())


# ── auth ────────────────────────────────────────────────────────────────


def test_load_credentials_missing_token_raises_with_hint() -> None:
    with pytest.raises(GoogleAuthError, match="google-auth"):
        load_credentials(Path("/nope/credentials.json"), Path("/nope/token.json"))
