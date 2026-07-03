"""Read-only clock tool.

Returns the current UTC time and (optionally) the same instant in a named
IANA timezone. Used as the canonical `safe` tool example.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext


class GetTimeArgs(BaseModel):
    timezone: str | None = Field(
        default=None,
        description="IANA timezone (e.g. 'America/Santiago'). Omit for UTC only.",
    )


class GetTimeTool(Tool[GetTimeArgs, dict[str, Any]]):
    name = "get_time"
    description = "Return the current time. Optionally also in a named IANA timezone."
    args_schema = GetTimeArgs
    sensitivity = "safe"

    async def execute(self, args: GetTimeArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx  # no context needed
        now_utc = datetime.now(UTC)
        result: dict[str, Any] = {
            "utc": now_utc.isoformat(),
            "timestamp": now_utc.timestamp(),
            "human_utc": now_utc.strftime("%H:%M"),
        }
        if args.timezone:
            try:
                tz = ZoneInfo(args.timezone)
            except ZoneInfoNotFoundError as e:
                raise ValueError(f"unknown timezone {args.timezone!r}") from e
            local = now_utc.astimezone(tz)
            result["local"] = local.isoformat()
            result["timezone"] = args.timezone
            # Human-readable fields so a literal model can quote them directly
            # instead of transcribing the ISO timestamp. Both languages: a
            # Spanish-only date drags an English turn into Spanish (KI-39).
            result["human_local"] = local.strftime("%H:%M")
            result["human_date"] = _format_date_es(local)
            result["human_date_en"] = _format_date_en(local)
        return result


_WEEKDAYS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
_MONTHS_ES = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]


_WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_MONTHS_EN = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


def _format_date_es(dt: datetime) -> str:
    return f"{_WEEKDAYS_ES[dt.weekday()]} {dt.day} de {_MONTHS_ES[dt.month - 1]} de {dt.year}"


def _format_date_en(dt: datetime) -> str:
    """Manual month/weekday names: strftime follows LC_TIME, which may be es_*."""
    return f"{_WEEKDAYS_EN[dt.weekday()]}, {_MONTHS_EN[dt.month - 1]} {dt.day}, {dt.year}"
