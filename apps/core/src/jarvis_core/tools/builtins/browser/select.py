"""Record an observed entity for follow-ups without clicking it."""

from __future__ import annotations

from typing import Any

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.click import BrowserClickArgs


class BrowserSelectTool(Tool[BrowserClickArgs, dict[str, Any]]):
    name = "browser_select"
    description = (
        "Select the single observed item you are describing, using its latest vN:ref, "
        "so 'open it' or 'read it' on the next turn refers to that item. Does not click."
    )
    args_schema = BrowserClickArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserClickArgs, ctx: ToolContext) -> dict[str, Any]:
        raise ToolError("browser_select requires a conversation-owned browser actor")
