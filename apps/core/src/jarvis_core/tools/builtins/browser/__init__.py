"""Browser automation tools — Playwright-backed Chromium session."""

from __future__ import annotations

from jarvis_core.tools.builtins.browser.click import BrowserClickTool
from jarvis_core.tools.builtins.browser.close import BrowserCloseTool
from jarvis_core.tools.builtins.browser.extract import BrowserExtractTool
from jarvis_core.tools.builtins.browser.fill import BrowserFillTool
from jarvis_core.tools.builtins.browser.open import BrowserOpenTool

__all__ = [
    "BrowserClickTool",
    "BrowserCloseTool",
    "BrowserExtractTool",
    "BrowserFillTool",
    "BrowserOpenTool",
]
