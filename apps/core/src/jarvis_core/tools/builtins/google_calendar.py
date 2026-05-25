"""Google Calendar tools.

`calendar_list_events` is read-only (`safe`); `calendar_create_event` has a
side effect on the user's calendar, so it is `confirm` — the dispatcher gates
it behind human consent per CLAUDE.md.

Both delegate to a `CalendarClient`; the blocking googleapiclient calls run in
a thread. A missing/unauthorised token surfaces as a `ToolError` with the
exact fix-it command (`jarvis google-auth`).
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.integrations.google.auth import GoogleAuthError
from jarvis_core.integrations.google.calendar import CalendarClient
from jarvis_core.tools.base import Tool, ToolContext, ToolError


class CalendarListEventsArgs(BaseModel):
    max_results: int = Field(
        default=10, ge=1, le=50, description="Máximo de eventos próximos a devolver."
    )
    time_min: str | None = Field(
        default=None,
        description="ISO-8601 desde cuándo listar. Omitir = ahora.",
    )


class CalendarListEventsTool(Tool[CalendarListEventsArgs, dict[str, Any]]):
    name = "calendar_list_events"
    description = "Listar los próximos eventos del Google Calendar del señor (solo lectura)."
    args_schema = CalendarListEventsArgs
    sensitivity = "safe"

    def __init__(self, client: CalendarClient) -> None:
        self._client = client

    async def execute(self, args: CalendarListEventsArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            events = await asyncio.to_thread(
                self._client.list_events,
                max_results=args.max_results,
                time_min=args.time_min,
            )
        except GoogleAuthError as exc:
            raise ToolError(str(exc)) from exc
        return {"count": len(events), "events": events}


class CalendarCreateEventArgs(BaseModel):
    summary: str = Field(description="Título del evento.")
    start: str = Field(description="Inicio en ISO-8601 (ej. 2026-05-25T15:00:00).")
    end: str = Field(description="Fin en ISO-8601 (ej. 2026-05-25T16:00:00).")
    description: str | None = Field(default=None, description="Detalle opcional del evento.")
    timezone: str | None = Field(
        default=None,
        description="IANA timezone (ej. America/Santiago). Omitir = default del calendario.",
    )


class CalendarCreateEventTool(Tool[CalendarCreateEventArgs, dict[str, Any]]):
    name = "calendar_create_event"
    description = "Crear un evento en el Google Calendar del señor. Requiere confirmación."
    args_schema = CalendarCreateEventArgs
    sensitivity = "confirm"

    def __init__(self, client: CalendarClient) -> None:
        self._client = client

    async def execute(self, args: CalendarCreateEventArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            event = await asyncio.to_thread(
                self._client.create_event,
                summary=args.summary,
                start=args.start,
                end=args.end,
                description=args.description,
                timezone=args.timezone,
            )
        except GoogleAuthError as exc:
            raise ToolError(str(exc)) from exc
        return {"created": True, "event": event}
