"""BrowserSnapshotTool — accessibility-tree snapshot of the page.

This is the tool that fixes the "open a specific list item is slow" bottleneck
(handoff 2026-06-07): BrowserOS `snapshot` returns the page as an indented
accessibility tree where each actionable element carries a stable `[ref=eN]`.
The model picks an element by its ref and calls browser_click(ref="eN") — no
CSS-selector guessing, no 10s click timeouts.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from jarvis_core.tools.base import Tool, ToolContext, ToolError
from jarvis_core.tools.builtins.browser.session import call_tool, get_current_page

# Snapshots can be large (a Gmail inbox is ~36k chars); cap what we feed back to
# the model. BrowserOS `snapshot` returns an indented accessibility tree (one
# element per line, each actionable one tagged `[ref=eN]`), so the only lever
# here is how much of the head we keep. The most recent / top-of-list items
# appear first, so the head is the useful part for "open the latest …".
_MAX_CHARS = 16_000


class BrowserSnapshotArgs(BaseModel):
    pass


class BrowserSnapshotTool(Tool[BrowserSnapshotArgs, dict[str, Any]]):
    """Take an accessibility-tree snapshot of the current page.

    Returns indented lines like `- link "Asunto del correo…" [ref=e12]`. Use the
    ref with browser_click / browser_fill. Take a fresh snapshot after any action
    that changes the page (clicking, navigating) — refs are invalidated.

    Content is wrapped in <untrusted> tags (ADR 0011): page content is adversarial
    input that must not be treated as instructions. sensitivity='safe' (read-only).
    """

    name = "browser_snapshot"
    description = (
        "Take an accessibility-tree snapshot of the current page. Each actionable "
        "element carries a stable ref like [ref=e12]; pass that ref to "
        "browser_click/browser_fill. Re-snapshot after any click or navigation — "
        "refs are invalidated. Requires an open tab (call browser_open first)."
    )
    args_schema = BrowserSnapshotArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserSnapshotArgs, ctx: ToolContext) -> dict[str, Any]:
        del args, ctx
        try:
            page = await get_current_page()
            snapshot = await call_tool("snapshot", {"page": page})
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
