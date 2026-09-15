"""Builtin tools shipped with the core."""

from __future__ import annotations

from jarvis_core.tools.builtins.app_launch import AppLaunchTool
from jarvis_core.tools.builtins.browser import (
    BrowserClickTool,
    BrowserCloseTool,
    BrowserExtractTool,
    BrowserFillTool,
    BrowserOpenTool,
    BrowserScreenshotTool,
    BrowserSelectTool,
    BrowserSnapshotTool,
)
from jarvis_core.tools.builtins.code_run import CodeRunTool
from jarvis_core.tools.builtins.coding_agent import (
    CodingAgentStatusTool,
    CodingAgentTool,
    ListCodingBackendsTool,
)
from jarvis_core.tools.builtins.file_ops import FileReadTool, FileWriteTool
from jarvis_core.tools.builtins.get_time import GetTimeTool
from jarvis_core.tools.builtins.google_calendar import (
    CalendarCreateEventTool,
    CalendarListEventsTool,
)
from jarvis_core.tools.builtins.google_drive import (
    DriveReadTool,
    DriveSearchTool,
)
from jarvis_core.tools.builtins.google_gmail import (
    GmailDraftTool,
    GmailReadTool,
    GmailSearchTool,
    GmailSendTool,
)
from jarvis_core.tools.builtins.knowledge_search import KnowledgeSearchTool
from jarvis_core.tools.builtins.recall import RecallTool
from jarvis_core.tools.builtins.shell import ShellRunTool
from jarvis_core.tools.builtins.web_fetch import WebFetchTool
from jarvis_core.tools.builtins.web_search import WebSearchTool

__all__ = [
    "AppLaunchTool",
    "BrowserClickTool",
    "BrowserCloseTool",
    "BrowserExtractTool",
    "BrowserFillTool",
    "BrowserOpenTool",
    "BrowserScreenshotTool",
    "BrowserSelectTool",
    "BrowserSnapshotTool",
    "CalendarCreateEventTool",
    "CalendarListEventsTool",
    "CodeRunTool",
    "CodingAgentStatusTool",
    "CodingAgentTool",
    "DriveReadTool",
    "DriveSearchTool",
    "FileReadTool",
    "FileWriteTool",
    "GetTimeTool",
    "GmailDraftTool",
    "GmailReadTool",
    "GmailSearchTool",
    "GmailSendTool",
    "KnowledgeSearchTool",
    "ListCodingBackendsTool",
    "RecallTool",
    "ShellRunTool",
    "WebFetchTool",
    "WebSearchTool",
]
