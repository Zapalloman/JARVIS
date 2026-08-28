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
import os
import re
import shutil
import time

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
    "- On success: respond with ONE short sentence in the SAME language the "
    '"User query" below is written in — the user context above is for '
    "disambiguating place names, NOT for choosing the reply language (a user "
    "in Chile asking in English gets an English answer). The sentence must "
    "contain the concrete data point. No preamble, no markdown headings, "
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
    model: str | None = None,
    deadline: float | None = None,
) -> str:
    """Run `opencode run <wrapped query>` and return the final answer text.

    Wraps `query` in the anti-hallucination directive. `timezone` (IANA name
    like "America/Santiago") is passed as user context so opencode can
    disambiguate place names — empirically required for cities that share
    names across countries (Santiago, Córdoba, San José, etc.).

    Env knobs (KI-30 — latency variance 8s→59s on the same query):
      - JARVIS_OPENCODE_MODEL: pin the model (`provider/model`, passed as
        `-m`). Unset = opencode's own default, which is NOT pinned in its
        config and is a suspect for the variance.
      - JARVIS_OPENCODE_DEADLINE: seconds before the subprocess is killed
        (default 90).

    `model` (explicit arg, from the Router v2 execution tier) overrides the
    env default — but an explicit `JARVIS_OPENCODE_MODEL` still wins (manual
    pin beats the tier).

    Returns the data point on success, or the `NO_DATA` sentinel on any
    failure (opencode missing, timeout, launch error, or opencode itself
    emitting NO_DATA). Never raises.
    """
    opencode_bin = shutil.which("opencode")
    if opencode_bin is None:
        _log.warning("opencode not found in PATH; realtime delegation unavailable")
        return NO_DATA

    if deadline is None:
        try:
            deadline = float(os.getenv("JARVIS_OPENCODE_DEADLINE", "") or 90.0)
        except ValueError:
            deadline = 90.0
    env_model = os.getenv("JARVIS_OPENCODE_MODEL") or None
    chosen_model = env_model or model or None

    wrapped = _REALTIME_DIRECTIVE.format(
        user_context=_build_user_context(timezone),
        query=query,
    )
    argv = [opencode_bin, "run"]
    if chosen_model:
        argv += ["-m", chosen_model]
    argv.append(wrapped)

    _log.info(
        "cli-agent: running opencode (model=%s) for query=%r",
        chosen_model or "default",
        query[:80],
    )
    t0 = time.monotonic()
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=deadline)
        except TimeoutError:
            proc.kill()
            _log.warning(
                "cli-agent: TIMING opencode=%.1fs outcome=timeout (deadline %.0fs) query=%r",
                time.monotonic() - t0,
                deadline,
                query[:80],
            )
            return NO_DATA
    except OSError as e:
        _log.error("cli-agent: failed to launch opencode: %s", e)
        return NO_DATA

    elapsed = time.monotonic() - t0
    raw = stdout.decode(errors="replace")
    answer = _extract_answer(raw)
    if answer == NO_DATA:
        # stderr tail is the only clue for WHY (rate limit, tool failure, …).
        err_tail = stderr.decode(errors="replace").strip()[-300:]
        _log.warning(
            "cli-agent: TIMING opencode=%.1fs outcome=no_data query=%r stderr=%r",
            elapsed,
            query[:80],
            err_tail,
        )
    else:
        _log.info(
            "cli-agent: TIMING opencode=%.1fs outcome=ok query=%r answer=%r",
            elapsed,
            query[:80],
            answer[:120],
        )
    return answer
