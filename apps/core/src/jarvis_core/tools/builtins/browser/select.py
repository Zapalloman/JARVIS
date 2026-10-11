"""Record an observed entity for follow-ups without clicking it."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError


class BrowserSelectArgs(BaseModel):
    ref: str = Field(
        description="Exact current candidate ref, or 'none' if no unique match exists."
    )


class BrowserSelectTool(Tool[BrowserSelectArgs, dict[str, Any]]):
    name = "browser_select"
    description = (
        "Select one observed item for subsequent 'open it' or 'read it'. "
        "Copy its exact candidate ref. Use 'none' for missing/ambiguous matches. Does not click."
    )
    args_schema = BrowserSelectArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserSelectArgs, ctx: ToolContext) -> dict[str, Any]:
        raise ToolError("browser_select requires a conversation-owned browser actor")
