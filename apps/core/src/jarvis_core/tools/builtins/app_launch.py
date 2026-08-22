"""AppLaunchTool — launch a desktop application by friendly alias.

Only apps explicitly listed in JARVIS_ALLOWED_APPS (comma-separated) can be
launched. Each alias maps to a platform command via a hardcoded table. The user
can extend the mapping by subclassing or injecting `extra_map`.

sensitivity = "confirm": user approves every launch.
"""

from __future__ import annotations

import asyncio
import sys
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError

# Alias → command mapping (Linux-first; macOS overrides via _MAC_OVERRIDES).
# Commands are intentionally simple; no shell injection surface since we use
# asyncio.create_subprocess_exec (list, not string).
#
# NOTE: "browser" is intentionally absent. Web navigation is handled by the
# browser_open / browser_click / browser_fill tools (BrowserOS MCP, Phase 3g).
# Using xdg-open would open a browser outside Jarvis's control.
_LINUX_COMMANDS: dict[str, list[str]] = {
    "terminal": ["x-terminal-emulator"],
    "files": ["xdg-open", "."],
    "calculator": ["gnome-calculator"],
    "editor": ["xdg-open", "."],
    "text-editor": ["gedit"],
    "music": ["xdg-open", "music://"],
}

_MAC_OVERRIDES: dict[str, list[str]] = {
    # Core (already validated on Linux, now with real macOS commands)
    "terminal": ["open", "-a", "Terminal"],
    "files": ["open", "."],
    "finder": ["open", "."],
    "calculator": ["open", "-a", "Calculator"],
    "editor": ["open", "-a", "TextEdit"],
    "text-editor": ["open", "-a", "TextEdit"],
    "music": ["open", "-a", "Music"],
    # macOS productivity (common voice requests — allowed via JARVIS_ALLOWED_APPS)
    "calendar": ["open", "-a", "Calendar"],
    "mail": ["open", "-a", "Mail"],
    "preview": ["open", "-a", "Preview"],
    "activity-monitor": ["open", "-a", "Activity Monitor"],
    # System Settings via URL scheme (works on both Ventura+ "System Settings"
    # and older "System Preferences"; `open -a "System Settings"` fails on old
    # macOS, while the URL scheme is backwards-compatible).
    "settings": ["open", "x-apple.systempreferences:"],
    "system-settings": ["open", "x-apple.systempreferences:"],
    "preferences": ["open", "x-apple.systempreferences:"],
    "system-preferences": ["open", "x-apple.systempreferences:"],
}

_COMMAND_MAP: dict[str, list[str]] = _MAC_OVERRIDES if sys.platform == "darwin" else _LINUX_COMMANDS


class AppLaunchArgs(BaseModel):
    app: str = Field(
        description=(
            "App alias to launch (e.g. 'terminal', 'files', 'calculator', 'editor'). "
            "Must be in the allowed-apps list. "
            "Do NOT use this for browser/web navigation — use browser_open instead."
        )
    )


class AppLaunchTool(Tool[AppLaunchArgs, dict[str, Any]]):
    """Launch a desktop application by alias.

    For web navigation (opening URLs, entering websites), use browser_open instead —
    that drives the owner's real browser (BrowserOS) which they can watch and approve.

    Args:
        allowed: set of allowed alias strings (from JARVIS_ALLOWED_APPS).
        extra_map: optional alias→command overrides that extend/replace the defaults.
    """

    name = "app_launch"
    description = (
        "Launch a desktop application by its alias (terminal, files, calculator, editor, …). "
        "Do NOT use this for browser/web navigation — use browser_open for that."
    )
    args_schema = AppLaunchArgs
    sensitivity = "confirm"

    def __init__(
        self,
        allowed: set[str],
        extra_map: dict[str, list[str]] | None = None,
    ) -> None:
        self._allowed = {a.strip().lower() for a in allowed}
        self._commands = dict(_COMMAND_MAP)
        if extra_map:
            self._commands.update(extra_map)

    async def execute(self, args: AppLaunchArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        alias = args.app.strip().lower()

        if alias not in self._allowed:
            raise ToolError(
                f"App {alias!r} is not in the allowed-apps list. "
                f"Allowed: {sorted(self._allowed)}"
            )

        cmd = self._commands.get(alias)
        if cmd is None:
            raise ToolError(
                f"No command mapping found for app alias {alias!r}. "
                "Add it via extra_map or update JARVIS_ALLOWED_APPS."
            )

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        # Don't wait — app runs detached. Give it 0.5 s to fail on exec error.
        try:
            _, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=0.5)
            if proc.returncode not in (None, 0):
                stderr_msg = stderr_b.decode(errors="replace").strip()
                raise ToolError(f"App {alias!r} exited with code {proc.returncode}: {stderr_msg}")
        except TimeoutError:
            # Expected: the app is still running — that's fine.
            pass

        return {"launched": alias, "command": cmd}
