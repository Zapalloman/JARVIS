"""Google Calendar client — thin wrapper over the Calendar v3 service.

The googleapiclient service is injectable (``service=...``) so the tools can be
unit-tested with a mock and no live API calls or google libraries installed.
When not injected, it is built lazily from the stored OAuth token.

All calls are synchronous (googleapiclient is blocking); the tools run them in
a thread so the event loop stays responsive.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jarvis_core.integrations.google.auth import (
    DEFAULT_SCOPES,
    build_service,
    execute_request,
    load_credentials,
)


def _simplify(event: dict[str, Any]) -> dict[str, Any]:
    """Project a raw Calendar event down to the fields a model needs to quote."""
    start = event.get("start", {})
    end = event.get("end", {})
    return {
        "id": event.get("id"),
        "summary": event.get("summary", "(sin título)"),
        "start": start.get("dateTime") or start.get("date"),
        "end": end.get("dateTime") or end.get("date"),
        "location": event.get("location"),
        "link": event.get("htmlLink"),
    }


class CalendarClient:
    """Authorised access to one Google Calendar (default: the primary one)."""

    def __init__(
        self,
        *,
        credentials_path: Path,
        token_path: Path,
        scopes: tuple[str, ...] = DEFAULT_SCOPES,
        calendar_id: str = "primary",
        service: Any | None = None,
    ) -> None:
        self._credentials_path = credentials_path
        self._token_path = token_path
        self._scopes = scopes
        self._calendar_id = calendar_id
        self._service = service  # injected in tests; built lazily otherwise

    def _svc(self) -> Any:
        if self._service is None:
            creds = load_credentials(self._credentials_path, self._token_path, self._scopes)
            self._service = build_service("calendar", "v3", creds)
        return self._service

    def list_events(
        self, *, max_results: int = 10, time_min: str | None = None
    ) -> list[dict[str, Any]]:
        """Upcoming events ordered by start time. ``time_min`` defaults to now (UTC)."""
        if time_min is None:
            time_min = datetime.now(UTC).isoformat()
        resp = execute_request(
            self._svc()
            .events()
            .list(
                calendarId=self._calendar_id,
                timeMin=time_min,
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime",
            )
        )
        return [_simplify(e) for e in resp.get("items", [])]

    def create_event(
        self,
        *,
        summary: str,
        start: str,
        end: str,
        description: str | None = None,
        timezone: str | None = None,
    ) -> dict[str, Any]:
        """Create a timed event. ``start``/``end`` are ISO-8601 datetime strings."""
        body: dict[str, Any] = {
            "summary": summary,
            "start": {"dateTime": start},
            "end": {"dateTime": end},
        }
        if description:
            body["description"] = description
        if timezone:
            body["start"]["timeZone"] = timezone
            body["end"]["timeZone"] = timezone
        created = execute_request(
            self._svc().events().insert(calendarId=self._calendar_id, body=body)
        )
        return _simplify(created)
