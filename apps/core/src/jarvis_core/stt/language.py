"""Lightweight ES/EN language guess for transcripts (Phase 4.2.1).

Parakeet-TDT's transducer result usually carries no language tag, so the
STT endpoint used to fall back to a hardcoded "es" even for clearly English
audio — and the PWA then spoke English replies with the Spanish placeholder
voice (ST-24 feedback #1). Jarvis is bilingual ES/EN by design (D5), so a
tiny stopword vote over the *transcript text* is enough; anything ambiguous
stays on the given default. Zero dependencies, microseconds per call.
"""

from __future__ import annotations

import re

# Distinctive high-frequency words only. Words common to both languages
# ("me", "no", "a", "un" in casual EN speech…) are deliberately absent —
# they would just add noise to the vote.
_ES_WORDS = frozenset(
    """
    el la los las una unos unas de del al que y o pero en es está estás son
    ser para por con como qué cómo cuál cuándo dónde quién sí se le lo mi tu
    su hay este esta esto ese esa eso hola gracias buenos buenas días tardes
    noches señor favor puedes puede dime dame hazme ábreme abre pon ponme
    busca búscame correo tiempo hora hoy ayer cuánto cuánta necesito quiero
    """.split()
)
_EN_WORDS = frozenset(
    """
    the an of to is are was were what how which when where who yes you he she
    it my your his her its their there this that these those hello hi thanks
    thank good morning evening afternoon night sir please can could would
    should tell give make open put search find email weather time today
    tomorrow yesterday about facts news send read show turn
    """.split()
)
# Any of these characters is a strong Spanish signal on its own.
_ES_CHARS = frozenset("áéíóúüñ¿¡")

_WORD_RE = re.compile(r"[a-záéíóúüñ']+")


def guess_language_es_en(text: str, default: str = "es") -> str:
    """Return "es" or "en" for *text*; *default* when the vote is a tie."""
    lowered = text.lower()
    if any(ch in _ES_CHARS for ch in lowered):
        return "es"
    words = _WORD_RE.findall(lowered)
    es_votes = sum(1 for w in words if w in _ES_WORDS)
    en_votes = sum(1 for w in words if w in _EN_WORDS)
    if en_votes > es_votes:
        return "en"
    if es_votes > en_votes:
        return "es"
    return default
