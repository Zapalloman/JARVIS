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
_LINUX_COMMANDS: dict[str, list[str]] = {
    "browser": ["xdg-open", "https://"],
    "terminal": ["x-terminal-emulator"],
    "files": ["xdg-open", "."],
    "calculator": ["gnome-calculator"],
    "editor": ["xdg-open", "."],
    "text-editor": ["gedit"],
    "music": ["xdg-open", "music://"],
}

_MAC_OVERRIDES: dict[str, list[str]] = {
    "browser": ["open", "-a", "Safari"],
    "terminal": ["open", "-a", "Terminal"],
    "files": ["open", "."],
    "calculator": ["open", "-a", "Calculator"],
    "editor": ["open", "-a", "TextEdit"],
    "text-editor": ["open", "-a", "TextEdit"],
    "music": ["open", "-a", "Music"],
}

_COMMAND_MAP: dict[str, list[str]] = (
    _MAC_OVERRIDES if sys.platform == "darwin" else _LINUX_COMMANDS
)


class AppLaunchArgs(BaseModel):
    app: str = Field(
        description=(
            "App alias to launch (e.g. 'browser', 'terminal', 'files', "
            "'calculator', 'editor'). Must be in the allowed-apps list."
        )
    )


class AppLaunchTool(Tool[AppLaunchArgs, dict[str, Any]]):
    """Launch a desktop application by alias.

    Args:
        allowed: set of allowed alias strings (from JARVIS_ALLOWED_APPS).
        extra_map: optional alias→command overrides that extend/replace the defaults.
    """

    name = "app_launch"
    description = (
        "Launch a desktop application by its alias "
        "(browser, terminal, files, calculator, editor, …)."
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
                raise ToolError(
                    f"App {alias!r} exited with code {proc.returncode}: {stderr_msg}"
                )
        except TimeoutError:
            # Expected: the app is still running — that's fine.
            pass

        return {"launched": alias, "command": cmd}
