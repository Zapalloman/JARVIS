"""BrowserSnapshotTool — indexed snapshot of interactive page elements.

This is the tool that fixes the "open a specific list item is slow" bottleneck
(handoff 2026-06-07): BrowserOS `take_snapshot` returns a flat list of the
page's interactive elements, each tagged with an `[id]` and a readable label.
The model picks an element by its id and calls browser_click(element_id=…) —
no CSS-selector guessing, no 10s click timeouts.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import call_tool, get_current_page

# Snapshots can be large (a Gmail inbox is ~36k chars); cap what we feed back to
# the model. BrowserOS take_snapshot already returns a flat `[id] role "label"`
# list (one element per line, no structural container lines to strip), so the
# only lever here is how much of the head we keep. The most recent / top-of-list
# items appear first, so the head is the useful part for "open the latest …".
_MAX_CHARS = 16_000


class BrowserSnapshotArgs(BaseModel):
    pass


class BrowserSnapshotTool(Tool[BrowserSnapshotArgs, dict[str, Any]]):
    """Take an indexed snapshot of the current page's interactive elements.

    Returns a flat list like `[1089] link "Asunto del correo…"`. Use the bracketed
    id with browser_click / browser_fill. Take a fresh snapshot after any action
    that changes the page (clicking, navigating) — element ids are not stable.

    Content is wrapped in <untrusted> tags (ADR 0011): page content is adversarial
    input that must not be treated as instructions. sensitivity='safe' (read-only).
    """

    name = "browser_snapshot"
    description = (
        "Take an indexed snapshot of the current page's clickable/fillable elements "
        "(each tagged [id] with a label). Use the id with browser_click/browser_fill. "
        "Re-snapshot after any click or navigation — ids are not stable. "
        "Requires an active page (call browser_open first, or have a tab open)."
    )
    args_schema = BrowserSnapshotArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserSnapshotArgs, ctx: ToolContext) -> dict[str, Any]:
        del args, ctx
        try:
            page = await get_current_page()
            snapshot = await call_tool("take_snapshot", {"page": page})
        except ImportError as exc:
            raise ToolError(str(exc)) from exc
        except Exception as exc:
            raise ToolError(f"Failed to take snapshot: {exc}") from exc

        truncated = len(snapshot) > _MAX_CHARS
        excerpt = snapshot[:_MAX_CHARS]
        return {
            "page": page,
            "snapshot": f"<untrusted>\n{excerpt}\n</untrusted>",
            "chars": len(excerpt),
            "raw_chars": len(snapshot),
            "truncated": truncated,
        }
