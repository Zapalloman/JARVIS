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
from dataclasses import dataclass
from typing import Final, Literal, get_args

from jarvis_core.llm.base import ChatMessage, LLMProvider

Difficulty = Literal["trivial", "standard", "hard"]
Sensitivity = Literal["technical-public", "personal-sensitive", "biometric"]

_VALID_DIFFICULTY: Final[frozenset[str]] = frozenset(get_args(Difficulty))
_VALID_SENSITIVITY: Final[frozenset[str]] = frozenset(get_args(Sensitivity))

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
    """Two-axis tagging of a single request."""

    difficulty: Difficulty
    sensitivity: Sensitivity
    rationale: str
    needs_tools: bool = False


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

# Keywords that strongly imply the *content* of the request will include
# personal data (email bodies, calendar events, credentials, PII). Phrases
# that only name a *workspace destination* under local control ("mis notas",
# "mis archivos", "mis documentos") were intentionally removed: writing to or
# reading from the local workspace does not by itself ship personal data to a
# cloud provider, and treating them as personal-sensitive made the consent
# gate fire on every workspace-touching turn (see 2026-05-19 handoff).
_TOOLS_KEYWORDS: Final[frozenset[str]] = frozenset(
    [
        # Spanish action verbs (imperative / infinitive)
        "busca",
        "buscar",
        "encuentra",
        "dame",
        "dime",
        "guarda",
        "escribe",
        "ejecuta",
        "abre",
        "lee",
        "envía",
        "mándame",
        "agenda",
        "recuérdame",
        "programa",
        "descarga",
        "crea",
        "lista",
        "muéstrame",
        # English action verbs
        "search",
        "find",
        "save",
        "write",
        "run",
        "execute",
        "open",
        "read",
        "send",
        "schedule",
        "remind",
        "fetch",
        "get",
        "check",
        "browse",
        "create",
        "download",
        "list",
        "show",
        # Real-time content nouns: these imply live data regardless of verb form.
        # "¿cuál es el clima hoy?" has no action verb but clearly needs a tool call.
        "noticias",
        "clima",
        "cotización",
        "temperatura",
        "pronóstico",
        "news",
        "weather",
        "forecast",
    ]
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

        # Short chat-only messages: skip tool detection even if an action word appears.
        is_chat_only = words <= _CHAT_ONLY_PHRASES or len(words) <= 2

        needs_tools = (not is_chat_only) and bool(words & _TOOLS_KEYWORDS)

        # Multi-word personal patterns checked first (higher precision)
        for phrase in _PERSONAL_KEYWORDS:
            if phrase in lower:
                return Classification(
                    difficulty="standard",
                    sensitivity="personal-sensitive",
                    rationale="rule: personal keyword detected",
                    needs_tools=needs_tools,
                )

        # Single-word technical/hard patterns
        if words & _HARD_KEYWORDS:
            return Classification(
                difficulty="hard",
                sensitivity="technical-public",
                rationale="rule: technical/coding keyword detected",
                needs_tools=needs_tools,
            )

        return Classification(
            difficulty="standard",
            sensitivity="technical-public",
            rationale="rule: default",
            needs_tools=needs_tools,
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
    raw_tools = data.get("needs_tools")
    needs_tools = bool(raw_tools) if isinstance(raw_tools, bool) else False
    return Classification(
        difficulty=difficulty,
        sensitivity=sensitivity,
        rationale=rationale,
        needs_tools=needs_tools,
    )
