"""CLI agent runner — delegates tool-using queries to opencode.

Instead of maintaining our own tool ecosystem (web search, browser, etc.),
we subprocess out to opencode which has battle-tested tools and real-time data
access via its own plugins (curl, bash, web search).

The runner returns the final human-readable answer from opencode's stdout,
stripping ANSI codes and intermediate tool output lines.
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil

_log = logging.getLogger(__name__)

# Matches ANSI escape sequences (colors, cursor movement, etc.)
_ANSI_RE = re.compile(r"\x1b(?:\[[0-9;]*[mGKHFABCDEJ]|[()][AB012]|\[\?[0-9;]*[hl])")


def _extract_answer(raw: str) -> str:
    """Return the final human-readable text from opencode's raw stdout.

    opencode output looks like:
        <ANSI progress lines>
        $ curl -s "https://api.example.com/..."
        {"raw": "json response"}
        <blank>
        The actual human-readable answer here.

    We strip ANSI, drop shell command lines and raw JSON blobs, and return
    the last non-empty prose block.
    """
    clean = _ANSI_RE.sub("", raw)
    lines: list[str] = []
    for line in clean.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        # Skip shell command echo lines
        if re.match(r"^\$\s", stripped):
            continue
        # Skip raw JSON responses
        if stripped.startswith(("{", "[")) and stripped.endswith(("}", "]")):
            continue
        lines.append(stripped)
    return lines[-1] if lines else raw.strip()


async def run_opencode(query: str, *, deadline: float = 90.0) -> str:
    """Run `opencode run <query>` and return the final answer text.

    Falls back gracefully when opencode is not installed or times out.
    Never raises — errors are returned as a string the LLM can reason about.
    """
    opencode_bin = shutil.which("opencode")
    if opencode_bin is None:
        _log.warning("opencode not found in PATH; tool delegation unavailable")
        return "error: opencode not installed"

    _log.info("cli-agent: running opencode for query=%r", query[:80])
    try:
        proc = await asyncio.create_subprocess_exec(
            opencode_bin,
            "run",
            query,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=deadline)
        except TimeoutError:
            proc.kill()
            _log.warning("cli-agent: opencode timed out after %.0fs", deadline)
            return "error: tool query timed out"
    except OSError as e:
        _log.error("cli-agent: failed to launch opencode: %s", e)
        return f"error: could not launch opencode: {e}"

    raw = stdout.decode(errors="replace")
    answer = _extract_answer(raw)
    _log.info("cli-agent: answer=%r", answer[:120])
    return answer
