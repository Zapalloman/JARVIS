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
from jarvis_core.tools.builtins.browser.session import (
    format_page_view,
    get_current_page,
    snapshot_page,
)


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
        "element carries a revision-qualified ref; copy its value exactly to "
        "browser_click/browser_fill. Open/click/fill already return a fresh revision; "
        "Refresh only when no current snapshot is available or refs are rejected. "
        "Requires an open tab (call browser_open first)."
    )
    args_schema = BrowserSnapshotArgs
    sensitivity = "safe"

    async def execute(self, args: BrowserSnapshotArgs, ctx: ToolContext) -> dict[str, Any]:
        del args, ctx
        try:
            page = await get_current_page()
            snapshot = await snapshot_page(page)
        except ImportError as exc:
            raise ToolError(str(exc)) from exc
        except Exception as exc:
            raise ToolError(f"Failed to take snapshot: {exc}") from exc

        return {"page": page, **format_page_view(snapshot)}
