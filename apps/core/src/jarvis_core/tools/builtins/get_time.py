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
        }
        if args.timezone:
            try:
                tz = ZoneInfo(args.timezone)
            except ZoneInfoNotFoundError as e:
                raise ValueError(f"unknown timezone {args.timezone!r}") from e
            local = now_utc.astimezone(tz)
            result["local"] = local.isoformat()
            result["timezone"] = args.timezone
        return result
