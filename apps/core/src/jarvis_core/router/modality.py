"""Execution-modality selector (Phase 3g).

This axis is **orthogonal** to the difficulty→model routing (the `router.yaml`
matrix / Phase 5.0): that picks *which model* answers; this picks *how Jarvis
acts* on a request. They compose — a "heavy" supervised-browser task still
uses the heavy model.

Three modalities the owner named (2026-05-26):

- ``fast_api`` — a first-class dispatcher/API tool (``calendar_*``, ``gmail_*``,
  ``file_*``) runs headless, instant and deterministic. The default whenever an
  API tool covers the intent.
- ``supervised_browser`` — Jarvis drives the owner's *real* browser (BrowserOS
  via MCP, always visible/headed) while the owner watches, pausing for
  confirmation at the irreversible step. For high-stakes actions the owner
  explicitly wants to oversee. When the supervised actor is unavailable the
  orchestrator downgrades to the best available actor — see
  ``supervised_available`` below.
- ``web`` — a read-only lookup (search / extract) via opencode delegation
  (Phase 3f) or ``browser_extract``: returns links/info, mutates nothing.

The selector is a **pure function** so it can be unit-tested without a router,
a dispatcher, or a browser.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, Literal

from jarvis_core.router.classifier import Classification

Modality = Literal["fast_api", "supervised_browser", "web"]


@dataclass(frozen=True)
class ModalityDecision:
    """The chosen execution modality for one actionable turn.

    ``downgraded_from`` is set when the owner asked for a modality that is not
    available yet (today: ``supervised_browser`` before Phase 3g.2). It records
    the original intent so the audit log shows *what was requested* alongside
    *what actually ran*.
    """

    modality: Modality
    reason: str
    downgraded_from: Modality | None = None


def _fold(text: str) -> str:
    """Lowercase + strip accents so 'envía'/'envia'/'ENVÍA' compare equal.

    Mirrors ``router.classifier._fold`` deliberately — duplicated here (3 lines)
    to avoid importing a private helper across modules.
    """
    return "".join(
        c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn"
    )


# Explicit "watch me operate the web UI" cues. Already folded (lowercase, no
# accents) so they match against `_fold(text)` directly. Substring match, not
# word match, because these are multi-word phrases. Extendable from
# `router.yaml` (`modality.browser_cues`) without touching code.
_DEFAULT_BROWSER_CUES: Final[tuple[str, ...]] = (
    # Spanish — browser + email/calendar (2026-08: Gmail/Calendar now browser-only)
    "en el navegador",
    "en mi navegador",
    "abre el navegador",
    "abre mi navegador",
    "entra a mi correo",
    "entra a mi cuenta",
    "entra a mi gmail",
    "entra a gmail",
    "muestrame en pantalla",
    "muestrame mi correo",
    "muestra mi correo",
    "mostrar mi correo",
    "mi correo",
    "correo electronico",
    "bandeja de entrada",
    "mi bandeja",
    "mi gmail",
    "mi calendario",
    "quiero ver como lo haces",
    "que te vea hacerlo",
    "de forma supervisada",
    "supervisado",
    # Short browser follow-ups with a live session (KI-28): pronoun forms the
    # substring cues miss ("ábrelo", "muéstramelo", "léemelo").
    "abrelo",
    "abrela",
    "abrirlo",
    "abrirla",
    "abrirlos",
    "abreme",
    "abremelo",
    "abremela",
    "muestramelo",
    "muestramela",
    "muestralo",
    "muestrala",
    "leelo",
    "leela",
    "leemelo",
    "leemela",
    "ensename",
    "ensenamelo",
    "ensenamela",
    "pasamelo",
    # English
    "in the browser",
    "open the browser",
    "log into my",
    "log in to my",
    "watch you do it",
    "supervised",
    "my email",
    "my inbox",
    "my calendar",
)


def select_modality(
    text: str,
    classification: Classification,
    *,
    has_api_tool: bool,
    supervised_available: bool = False,
    extra_browser_cues: Iterable[str] = (),
    semantic_browser_intent: bool = False,
    active_supervised_session: bool = False,
    browser_intent: bool | None = None,
) -> ModalityDecision | None:
    """Pick the execution modality for an actionable turn, or ``None`` for pure chat.

    Decision order:

    1. An explicit "watch me / in the browser" cue → ``supervised_browser``.
    1b. ``semantic_browser_intent`` (the embedding detector recognised browser
       intent without a literal cue, e.g. "léeme el correo") → same as a cue.
    2. *Sticky*: a supervised browser session is already open
       (``active_supervised_session``) and the turn is actionable →
       ``supervised_browser`` — stay in the browser the owner is watching
       instead of dropping back to the API on a follow-up that omits the cue.
    3. A live-data lookup (``needs_realtime``) → ``web``.
    4. An action with a first-class API tool (``needs_action_tool`` +
       ``has_api_tool``) → ``fast_api``.
    5. An action with no API tool → ``web`` (best-effort lookup; until 3g.2 the
       browser cannot act on the owner's behalf).
    6. Neither flag set → ``None`` — pure chat has no execution modality (so an
       open browser does NOT trap unrelated chit-chat like "qué hora es").

    When ``supervised_browser`` is selected but ``supervised_available`` is
    ``False`` (Phase 3g.2 not shipped, or disabled in config), the decision is
    downgraded to the best available actor (``fast_api`` if an API tool exists,
    else ``web``) and ``downgraded_from`` records the original intent.

    ``has_api_tool`` is supplied by the caller. For v1 the orchestrator uses
    ``classification.needs_action_tool`` as the proxy: the action path means a
    registered dispatcher tool will handle the turn.
    """
    folded = _fold(text)
    cues = _DEFAULT_BROWSER_CUES + tuple(_fold(c) for c in extra_browser_cues)
    explicit_browser = any(cue in folded for cue in cues)
    if browser_intent is not None:
        explicit_browser = browser_intent
        semantic_browser_intent = False
        active_supervised_session = False

    if explicit_browser:
        return _resolve_supervised(
            has_api_tool=has_api_tool,
            available=supervised_available,
            reason="explicit browser cue",
        )
    # Semantic browser intent (KI-28): a natural request like "léeme el correo"
    # matches no literal cue, but the embedding detector recognises it wants the
    # owner's browser. Treated like a cue so the first turn enters the browser
    # instead of narrating "no tengo acceso a tu correo".
    if semantic_browser_intent:
        return _resolve_supervised(
            has_api_tool=has_api_tool,
            available=supervised_available,
            reason="semantic browser intent",
        )
    # Sticky modality: once the owner is operating a supervised browser, keep
    # actionable follow-ups in that browser even when they omit the cue (fixes
    # the "costó 2 veces" loop where each follow-up dropped back to the API).
    actionable = classification.needs_action_tool or classification.needs_realtime
    if active_supervised_session and actionable:
        return _resolve_supervised(
            has_api_tool=has_api_tool,
            available=supervised_available,
            reason="active supervised browser session (sticky)",
        )
    if classification.needs_realtime:
        return ModalityDecision("web", "live-data lookup → web")
    if classification.needs_action_tool:
        if has_api_tool:
            return ModalityDecision("fast_api", "action with first-class API tool")
        return ModalityDecision("web", "action without API tool → best-effort lookup")
    return None


def _resolve_supervised(*, has_api_tool: bool, available: bool, reason: str) -> ModalityDecision:
    """Return supervised_browser when available, else the best downgrade."""
    if available:
        return ModalityDecision("supervised_browser", reason)
    fallback: Modality = "fast_api" if has_api_tool else "web"
    return ModalityDecision(
        fallback,
        f"{reason}; supervised browser not available yet (Phase 3g.2) → {fallback}",
        downgraded_from="supervised_browser",
    )
