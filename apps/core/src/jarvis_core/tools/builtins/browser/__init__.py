"""Browser automation tools — BrowserOS MCP backend."""

from __future__ import annotations

from jarvis_core.tools.builtins.browser.click import BrowserClickTool
from jarvis_core.tools.builtins.browser.close import BrowserCloseTool
from jarvis_core.tools.builtins.browser.extract import BrowserExtractTool
from jarvis_core.tools.builtins.browser.fill import BrowserFillTool
from jarvis_core.tools.builtins.browser.open import BrowserOpenTool
from jarvis_core.tools.builtins.browser.screenshot import BrowserScreenshotTool
from jarvis_core.tools.builtins.browser.select import BrowserSelectTool
from jarvis_core.tools.builtins.browser.snapshot import BrowserSnapshotTool

__all__ = [
    "BrowserClickTool",
    "BrowserCloseTool",
    "BrowserExtractTool",
    "BrowserFillTool",
    "BrowserOpenTool",
    "BrowserScreenshotTool",
    "BrowserSelectTool",
    "BrowserSnapshotTool",
]
