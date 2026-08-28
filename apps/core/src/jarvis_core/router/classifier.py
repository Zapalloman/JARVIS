"""Two-axis request classifier (difficulty x sensitivity).

The classifier wraps a small local LLM with a structured-output prompt. The
contract is intentionally narrow: text in, `Classification` out. The router
consumes the result; nothing else should depend on the classifier directly.

Output parsing is **tolerant**: small models often wrap JSON in code fences,
add a stray prose sentence, or pick a slightly off enum value. We extract the
first `{...}` block, validate enum membership, and fall back to a *safe
default* (`hard` + `personal-sensitive`) when anything is off — that default
keeps the request local and ungeared rather than letting bad classifier output
escalate to a cloud path.

Sensitivity values mirror ADR 0004; difficulty is intentionally simple
(`trivial`/`standard`/`hard`) and will be extended in a later phase once the
user has more specialized models to route to.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Final, Literal, Protocol, get_args

from jarvis_core.llm.base import ChatMessage, LLMProvider

Difficulty = Literal["trivial", "standard", "hard"]
Sensitivity = Literal["technical-public", "personal-sensitive", "biometric"]

_VALID_DIFFICULTY: Final[frozenset[str]] = frozenset(get_args(Difficulty))
_VALID_SENSITIVITY: Final[frozenset[str]] = frozenset(get_args(Sensitivity))


class RequestClassifier(Protocol):
    """The classifier contract the router consumes.

    Implemented by ``RuleBasedClassifier`` (keywords), the generative
    ``Classifier``, and the ``HybridClassifier`` (Phase 5.0) — the router must
    not care which one is configured.
    """

    async def classify(self, text: str) -> Classification: ...

# Conservative defaults applied when the model output cannot be parsed cleanly.
# Local-only + heavy → never accidentally escalates to cloud on parser failure.
_FALLBACK_DIFFICULTY: Difficulty = "hard"
_FALLBACK_SENSITIVITY: Sensitivity = "personal-sensitive"

CLASSIFIER_SYSTEM_PROMPT: Final[
    str
] = """You are the request classifier for a personal AI assistant.

Tag the user's message on TWO axes and emit JSON ONLY — no prose, no preamble,
no markdown fences.

DIFFICULTY:
- "trivial": small talk, greetings, the time, simple lookups; one short
  sentence answers it.
- "standard": medium reasoning — code review, summarizing a few paragraphs,
  scheduling, drafting a short email.
- "hard": deep reasoning — algorithm design, multi-step planning, large-context
  code synthesis, complex refactors.

SENSITIVITY:
- "technical-public": code, documentation, news, weather, public facts. Not
  about the user personally.
- "personal-sensitive": the user's emails, calendar, conversations, personal
  notes, finances, relationships, health.
- "biometric": voiceprints, identity embeddings, biometric data.

Return a single JSON object with exactly these keys:
{"difficulty": "<level>", "sensitivity": "<level>", "rationale": "<one short sentence>"}
"""


@dataclass(frozen=True)
class Classification:
    """Two-axis tagging of a single request.

    `needs_realtime` is True when the query asks for live data (current prices,
    today's weather, latest news). The orchestrator routes these to opencode
    which is forced to fetch from real APIs. False for static knowledge
    (definitions, history, math, code) — Scout answers from training data.

    `needs_action_tool` is True when the query asks Jarvis to *do* something
    via a local tool (write a file, launch an app, save a note). Pure-chat
    turns where both flags are False are streamed without any tool schemas
    at all — passing schemas to Scout (Llama 4 via Groq) triggers phantom
    tool calls to web_search-like names that don't exist, which Groq rejects
    with HTTP 400 (observed 2026-05-23).
    """

    difficulty: Difficulty
    sensitivity: Sensitivity
    rationale: str
    needs_realtime: bool = False
    needs_action_tool: bool = False


# Match the first balanced-looking JSON object. We don't need a real JSON
# parser here — `json.loads` does the validation; this regex just locates the
# block in possibly-messy LLM output.
_JSON_BLOCK_RE: Final[re.Pattern[str]] = re.compile(r"\{.*\}", re.DOTALL)


class Classifier:
    """Classify a single user message via a small local LLM."""

    def __init__(self, provider: LLMProvider, *, model: str | None = None) -> None:
        self._provider = provider
        self._model = model

    async def classify(self, text: str) -> Classification:
        """Run the classifier prompt against `text` and parse the result.

        Network or provider errors propagate as `LLMProviderError`. Malformed
        output never raises — it falls back to a safe-by-default classification.
        """
        messages = [
            ChatMessage(role="system", content=CLASSIFIER_SYSTEM_PROMPT),
            ChatMessage(role="user", content=text),
        ]
        resp = await self._provider.chat(
            messages,
            model=self._model,
            max_tokens=200,
            temperature=0.0,
        )
        return _parse(resp.content)


# ── Rule-based fast classifier ──────────────────────────────────────────

_HARD_KEYWORDS: Final[frozenset[str]] = frozenset(
    [
        # English
        "code",
        "debug",
        "refactor",
        "implement",
        "algorithm",
        "function",
        "class",
        "module",
        "architecture",
        "design",
        "performance",
        "optimize",
        "regex",
        "sql",
        "query",
        "api",
        "endpoint",
        "database",
        "script",
        "bash",
        "python",
        "javascript",
        "typescript",
        "rust",
        "go",
        "dockerfile",
        "kubernetes",
        "terraform",
        "ci/cd",
        # Spanish
        "código",
        "función",
        "algoritmo",
        "implementa",
        "refactoriza",
        "depura",
        "arquitectura",
        "diseña",
        "optimiza",
        "rendimiento",
        "consulta",
        "base de datos",
        "script",
        "programa",
    ]
)

# Real-time data signals: temporal markers + content nouns + search verbs.
# When any of these match, the query needs LIVE data from the internet —
# the LLM's training data is months old and will produce wrong answers
# (proven 2026-05-23: Kimi returned stale BTC/ETH prices, Gemini invented
# a Santiago temperature). The orchestrator routes these to opencode CLI
# which is forced to actually search via the wrapper in cli_agent.py.
#
# Pure action verbs (guarda, escribe, ejecuta) NOT included: those need
# the local Scout tool loop (file_write, etc.), not the realtime path.
_REALTIME_TEMPORAL: Final[frozenset[str]] = frozenset(
    [
        # Spanish — temporal "now/today/latest" markers
        "actual",
        "actuales",
        "hoy",
        "ahora",
        "último",
        "última",
        "últimos",
        "últimas",
        "reciente",
        "recientes",
        "vigente",
        # English
        "current",
        "today",
        "now",
        "latest",
        "recent",
        "live",
    ]
)

_REALTIME_NOUNS: Final[frozenset[str]] = frozenset(
    [
        # Spanish — inherently live content
        "precio",
        "precios",
        "cotización",
        "cotizaciones",
        "clima",
        "temperatura",
        "pronóstico",
        "noticia",
        "noticias",
        "marcador",
        # English
        "news",
        "weather",
        "forecast",
        "score",
        "scores",
        "stock",
        "stocks",
        "price",
        "prices",
    ]
)

_SEARCH_VERBS: Final[frozenset[str]] = frozenset(
    [
        # Spanish — explicit lookup intent
        "busca",
        "buscar",
        "encuentra",
        # English
        "search",
        "find",
        "fetch",
        "lookup",
    ]
)

_REALTIME_KEYWORDS: Final[frozenset[str]] = _REALTIME_TEMPORAL | _REALTIME_NOUNS | _SEARCH_VERBS

# Local action verbs: writing to workspace, launching apps, scheduling.
# These need the Scout tool loop (file_write, app_launch, schedule_*) and
# would *not* benefit from opencode delegation. Kept distinct from search
# verbs so that "guarda esto en mis notas" routes to the local tool loop
# instead of opencode.
_ACTION_VERBS: Final[frozenset[str]] = frozenset(
    [
        # Spanish — imperative action
        "guarda",
        "guárdalas",
        "guárdalo",
        "escribe",
        "ejecuta",
        "abre",
        "lee",
        "envía",
        "mándame",
        "manda",
        "agenda",
        "recuérdame",
        "programa",
        "descarga",
        "crea",
        "muéstrame",
        # English
        "save",
        "write",
        "run",
        "execute",
        "open",
        "send",
        "schedule",
        "remind",
        "create",
        "download",
        "launch",
    ]
)

# Productivity nouns: their mere presence means the turn is about the owner's
# mail/calendar, which the *local* tools (gmail_*, calendar_*) serve — so expose
# them to the model regardless of how the verb is conjugated. This is what makes
# "envíame un correo", "busca mis correos", "léeme el correo" all reach the tool
# loop despite clitics/conjugations the exact-verb match misses. Stored
# accent-folded; matched against folded words. (Router v2 carry-over, landed early
# because it blocked Gmail end-to-end — 2026-05-26.)
_PRODUCTIVITY_NOUNS: Final[frozenset[str]] = frozenset(
    [
        "correo",
        "correos",
        "email",
        "emails",
        "mail",
        "mails",
        "bandeja",
        "inbox",
        "calendario",
        "evento",
        "eventos",
        "agenda",
        "reunion",
        "reuniones",
        "cita",
        "citas",
        "recordatorio",
        "recordatorios",
        "borrador",
        "borradores",
        "drive",
        "archivo",
        "archivos",
        "documento",
        "documentos",
        "carpeta",
        "carpetas",
    ]
)


def _fold(text: str) -> str:
    """Lowercase + strip accents so 'envía'/'envia'/'ENVÍA' all compare equal."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn"
    )


# Action verbs matched accent-insensitively (handles "envia" vs "envía"), plus
# common imperative clitic/conjugation forms the exact set would miss.
_ACTION_VERB_CLITICS: Final[frozenset[str]] = frozenset(
    [
        "enviame",
        "envies",
        "envien",
        "enviar",
        "mandame",
        "mandar",
        "escribeme",
        "escribir",
        "agendame",
        "agendar",
        "leeme",
        "leelo",
        "leela",
        "leemelo",
        "leemela",
        "recuerdame",
        "muestrame",
        "muestramelo",
        "muestramela",
        "guardame",
        "creame",
        "borrar",
        # Browser follow-ups (KI-28): pronoun forms fall to pure chat without these.
        "abrelo",
        "abrela",
        "abrirla",
        "abrirlo",
        "abrirlos",
        "abreme",
        "abremelo",
        "abremela",
        "ensename",
        "ensenamelo",
        "ensenamela",
        "pasamelo",
    ]
)
_ACTION_VERBS_FOLDED: Final[frozenset[str]] = (
    frozenset(_fold(v) for v in _ACTION_VERBS) | _ACTION_VERB_CLITICS
)

# Conversation-only signals: if the message is purely one of these, tools are
# unlikely even if an action keyword appears (e.g. "cómo estás buscando trabajo").
_CHAT_ONLY_PHRASES: Final[frozenset[str]] = frozenset(
    [
        "hola",
        "hello",
        "hi",
        "gracias",
        "thanks",
        "ok",
        "okay",
        "sí",
        "no",
        "claro",
        "perfecto",
        "genial",
    ]
)

# Conversational "how are you" chitchat. These embed temporal words ("¿cómo
# estás hoy?") that would otherwise trip the realtime path and delegate a
# one-word answer to the slow opencode CLI (~20s for "bien", observed
# 2026-06-17). Matched as accent-folded substrings so they suppress
# realtime/action without affecting real data lookups ("Wordle de hoy").
_CHITCHAT_PATTERNS: Final[tuple[str, ...]] = (
    "como estas",
    "como te va",
    "como andas",
    "como te encuentras",
    "que tal",
    "how are you",
    "how is it going",
    "how do you do",
)

_PERSONAL_KEYWORDS: Final[frozenset[str]] = frozenset(
    [
        # English
        "my email",
        "my calendar",
        "my password",
        "my account",
        "my meeting",
        "my contacts",
        # Spanish
        "mi correo",
        "mi email",
        "mi calendario",
        "mi contraseña",
        "mi cuenta",
        "mi reunión",
        "mi agenda",
        "mis contactos",
    ]
)


class RuleBasedClassifier:
    """Instant keyword-based classifier — zero latency, zero API calls.

    Uses simple heuristics:
    - Coding / technical keywords → hard + technical-public
    - Personal data keywords → standard + personal-sensitive
    - Everything else → standard + technical-public (routes to fast cloud model)

    Accuracy is intentionally conservative: when in doubt it routes to the
    fast default (deepseek-flash), which handles the vast majority of
    conversational use cases fine.
    """

    async def classify(self, text: str) -> Classification:
        lower = text.lower()
        words = set(re.findall(r"\b\w+\b", lower))

        # Single-word utterances ("hola", "ok", "sí") OR a pure subset of
        # chat-only phrases ("hola gracias", "ok claro") skip realtime/action
        # detection. Two-word commands like "launch firefox" or "search BTC"
        # must still classify normally. "how are you"-style chitchat is also
        # chat-only even when it carries a temporal word ("¿cómo estás hoy?").
        folded_text = _fold(lower)
        is_chitchat = any(p in folded_text for p in _CHITCHAT_PATTERNS)
        is_chat_only = words <= _CHAT_ONLY_PHRASES or len(words) <= 1 or is_chitchat

        folded = {_fold(w) for w in words}
        productivity_hit = bool(folded & _PRODUCTIVITY_NOUNS)
        action_verb_hit = bool(folded & _ACTION_VERBS_FOLDED)
        # Mail/calendar intent is a *local* tool action — never delegate it to the
        # opencode realtime path (it can't see the owner's account), so a
        # productivity hit forces the action path and suppresses realtime.
        needs_action_tool = (not is_chat_only) and (action_verb_hit or productivity_hit)
        needs_realtime = (
            (not is_chat_only) and bool(words & _REALTIME_KEYWORDS) and not productivity_hit
        )

        # Multi-word personal patterns checked first (higher precision)
        for phrase in _PERSONAL_KEYWORDS:
            if phrase in lower:
                return Classification(
                    difficulty="standard",
                    sensitivity="personal-sensitive",
                    rationale="rule: personal keyword detected",
                    needs_realtime=needs_realtime,
                    needs_action_tool=needs_action_tool,
                )

        # Single-word technical/hard patterns
        if words & _HARD_KEYWORDS:
            return Classification(
                difficulty="hard",
                sensitivity="technical-public",
                rationale="rule: technical/coding keyword detected",
                needs_realtime=needs_realtime,
                needs_action_tool=needs_action_tool,
            )

        return Classification(
            difficulty="standard",
            sensitivity="technical-public",
            rationale="rule: default",
            needs_realtime=needs_realtime,
            needs_action_tool=needs_action_tool,
        )


def _parse(content: str) -> Classification:
    match = _JSON_BLOCK_RE.search(content)
    if match is None:
        return Classification(
            difficulty=_FALLBACK_DIFFICULTY,
            sensitivity=_FALLBACK_SENSITIVITY,
            rationale="classifier output had no JSON block; using safe default",
        )
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return Classification(
            difficulty=_FALLBACK_DIFFICULTY,
            sensitivity=_FALLBACK_SENSITIVITY,
            rationale="classifier JSON did not parse; using safe default",
        )
    if not isinstance(data, dict):
        return Classification(
            difficulty=_FALLBACK_DIFFICULTY,
            sensitivity=_FALLBACK_SENSITIVITY,
            rationale="classifier returned non-object JSON; using safe default",
        )
    raw_diff = data.get("difficulty")
    raw_sens = data.get("sensitivity")
    raw_rat = data.get("rationale", "")
    notes: list[str] = []
    if raw_diff in _VALID_DIFFICULTY:
        difficulty: Difficulty = raw_diff
    else:
        difficulty = _FALLBACK_DIFFICULTY
        notes.append(f"invalid difficulty {raw_diff!r}")
    if raw_sens in _VALID_SENSITIVITY:
        sensitivity: Sensitivity = raw_sens
    else:
        sensitivity = _FALLBACK_SENSITIVITY
        notes.append(f"invalid sensitivity {raw_sens!r}")
    rationale = str(raw_rat) if raw_rat else ""
    if notes:
        suffix = "; ".join(notes)
        rationale = f"{rationale} [parser: {suffix}]" if rationale else f"parser: {suffix}"
    # Accept both new and legacy keys so older classifier prompts keep working.
    raw_rt = data.get("needs_realtime", data.get("needs_tools"))
    needs_realtime = bool(raw_rt) if isinstance(raw_rt, bool) else False
    raw_action = data.get("needs_action_tool")
    needs_action_tool = bool(raw_action) if isinstance(raw_action, bool) else False
    return Classification(
        difficulty=difficulty,
        sensitivity=sensitivity,
        rationale=rationale,
        needs_realtime=needs_realtime,
        needs_action_tool=needs_action_tool,
    )
