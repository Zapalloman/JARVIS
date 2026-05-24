"""CLI agent runner — delegates real-time queries to opencode.

Instead of maintaining our own tool ecosystem (web search, browser, etc.),
we subprocess out to opencode which has battle-tested tools and real-time data
access via its own plugins (curl, bash, web search).

The query is wrapped in a strict anti-hallucination directive that forces
opencode to actually fetch data (not answer from its training) and to emit
the sentinel `NO_DATA` when it cannot. Callers branch on that sentinel
rather than letting Jarvis invent a number.

The runner returns the final human-readable answer from opencode's stdout,
stripping ANSI codes and intermediate tool output lines.
"""

from __future__ import annotations

import asyncio
import logging
import re
import shutil

_log = logging.getLogger(__name__)

# Sentinel returned by `run_opencode` when no real data could be fetched.
# Callers (orchestrator) check identity (`== NO_DATA`) to surface a refusal
# instead of feeding a guess back into the persona reformatter.
NO_DATA: str = "NO_DATA"

# Matches ANSI escape sequences (colors, cursor movement, etc.)
_ANSI_RE = re.compile(r"\x1b(?:\[[0-9;]*[mGKHFABCDEJ]|[()][AB012]|\[\?[0-9;]*[hl])")

# Detects the NO_DATA sentinel as a standalone token anywhere in opencode's
# output — opencode may emit it on its own line OR inside a final sentence.
_NO_DATA_RE = re.compile(r"\bNO_DATA\b")

# Wrapper that forces opencode to fetch live data instead of answering from
# its training corpus. Empirically (2026-05-23):
#   - opencode/Gemini invented a Santiago temperature without this directive.
#   - With the directive but no user-context, it queried wttr.in/Santiago which
#     resolves to Santiago, Spain (+32°C) instead of Santiago, Chile (+7°C).
# Hence the {user_context} block — the caller injects timezone/locale so
# opencode can disambiguate place names.
_REALTIME_DIRECTIVE = (
    "You are answering a real-time data query for a voice assistant.\n"
    "\n"
    "USER CONTEXT:\n"
    "{user_context}\n"
    "\n"
    "REQUIRED: Use real tools (web search, curl, APIs, bash commands) to "
    "fetch CURRENT data from the internet right now. Your training data is "
    "months old and will be wrong for prices, weather, news, scores, or "
    "anything time-sensitive.\n"
    "\n"
    "LOCATION DISAMBIGUATION: When a query mentions a place name that could "
    'be ambiguous (e.g., "Santiago" could mean Spain or Chile), prefer the '
    "country implied by the user's timezone/locale above. Use the full "
    'official name (e.g., "Santiago, Chile" not "Santiago") in API calls to '
    "avoid mismatches.\n"
    "\n"
    "RESPONSE FORMAT:\n"
    "- On success: respond with ONE short sentence in the user's language "
    "containing the concrete data point. No preamble, no markdown headings, "
    "no explanations of how you fetched it.\n"
    '  Example: "Bitcoin is at $76,500 USD." or '
    '"Santiago de Chile temperature is 7°C, hazy."\n'
    "- On failure (no API available, all searches failed, tool errors): "
    "respond with EXACTLY this token on its own line: NO_DATA\n"
    "  Do not guess. Do not fall back to training data. Emit NO_DATA.\n"
    "\n"
    "User query: {query}\n"
)


def _build_user_context(timezone: str | None) -> str:
    """Format the timezone/locale block embedded in the directive.

    Kept tiny on purpose — opencode/Gemini ignore long preambles. One or two
    lines that disambiguate location are enough.
    """
    if timezone is None:
        return "- (none provided)"
    # Derive a likely country hint from the IANA timezone region. For most
    # users this is "Continent/City" — the City part is a strong location clue.
    region_city = timezone.split("/", 1)[-1].replace("_", " ") if "/" in timezone else timezone
    return f"- Timezone: {timezone}\n- Implied user location: {region_city}"


def _extract_answer(raw: str) -> str:
    """Return the final human-readable text from opencode's raw stdout.

    opencode output looks like:
        <ANSI progress lines>
        $ curl -s "https://api.example.com/..."
        {"raw": "json response"}
        <blank>
        The actual human-readable answer here.

    We strip ANSI, drop shell command lines and raw JSON blobs, and return
    the last non-empty prose block. If the NO_DATA sentinel appears anywhere
    in the cleaned output, return it directly so callers can branch.
    """
    clean = _ANSI_RE.sub("", raw)

    if _NO_DATA_RE.search(clean):
        return NO_DATA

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


async def run_opencode(
    query: str,
    *,
    timezone: str | None = None,
    deadline: float = 90.0,
) -> str:
    """Run `opencode run <wrapped query>` and return the final answer text.

    Wraps `query` in the anti-hallucination directive. `timezone` (IANA name
    like "America/Santiago") is passed as user context so opencode can
    disambiguate place names — empirically required for cities that share
    names across countries (Santiago, Córdoba, San José, etc.).

    Returns the data point on success, or the `NO_DATA` sentinel on any
    failure (opencode missing, timeout, launch error, or opencode itself
    emitting NO_DATA). Never raises.
    """
    opencode_bin = shutil.which("opencode")
    if opencode_bin is None:
        _log.warning("opencode not found in PATH; realtime delegation unavailable")
        return NO_DATA

    wrapped = _REALTIME_DIRECTIVE.format(
        user_context=_build_user_context(timezone),
        query=query,
    )
    _log.info("cli-agent: running opencode for query=%r", query[:80])
    try:
        proc = await asyncio.create_subprocess_exec(
            opencode_bin,
            "run",
            wrapped,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, _stderr = await asyncio.wait_for(proc.communicate(), timeout=deadline)
        except TimeoutError:
            proc.kill()
            _log.warning("cli-agent: opencode timed out after %.0fs", deadline)
            return NO_DATA
    except OSError as e:
        _log.error("cli-agent: failed to launch opencode: %s", e)
        return NO_DATA

    raw = stdout.decode(errors="replace")
    answer = _extract_answer(raw)
    if answer is NO_DATA or answer == NO_DATA:
        _log.warning("cli-agent: opencode returned NO_DATA for query=%r", query[:80])
    else:
        _log.info("cli-agent: answer=%r", answer[:120])
    return answer
