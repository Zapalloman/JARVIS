"""Does the owner's turn ask to *look at* the desktop?

Fixed patterns on the owner's own text, like the memory and reminder commands:
the classifier only flags action verbs, so "¿qué tengo abierto?" would otherwise
be answered without tools. A match only makes the turn a tool turn; the model
still chooses `desktop_observe`, which is read-only.
"""

from __future__ import annotations

import re

from jarvis_core.router.modality import _fold

_DESKTOP = re.compile(
    r"\bque\s+(?:apps?|aplicaciones|programas|ventanas)?\s*(?:tengo|hay|esta[n]?)\s+abiert[oa]s?\b"
    r"|\bque\s+(?:tengo|hay|ves|aparece|se ve)\s+en\s+(?:la\s+|mi\s+)?pantalla\b"
    r"|\b(?:lee|leeme|revisa|mira)\s+(?:la\s+|mi\s+|esta\s+)?(?:ventana|pantalla)\b"
    r"|\bque\s+dice\s+(?:la|mi|esta|esa)\s+(?:ventana|nota|pantalla)\b"
    r"|\b(?:ventana|app|aplicacion)\s+activa\b"
    r"|\bwhat(?:'s|\s+is)?\s+(?:open|on\s+my\s+screen)\b"
    r"|\bwhat\s+(?:apps?|windows)\s+(?:are|do\s+i\s+have)\s+open\b"
)


def asks_about_desktop(text: str) -> bool:
    return _DESKTOP.search(_fold(text)) is not None
