"""Fixed patterns that make a desktop question a tool turn."""

from __future__ import annotations

import pytest

from jarvis_core.router.desktop_intent import asks_about_desktop


@pytest.mark.parametrize(
    "text",
    [
        "¿qué tengo abierto?",
        "Que apps tengo abiertas",
        "¿Qué aplicaciones hay abiertas?",
        "¿qué hay en mi pantalla?",
        "lee la ventana de Notas",
        "¿qué dice la nota que tengo abierta?",
        "¿cuál es la ventana activa?",
        "what's open on my mac",
        "what apps do I have open",
    ],
)
def test_desktop_questions_match(text: str) -> None:
    assert asks_about_desktop(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "¿qué hora es?",
        "abre Spotify",
        "¿está abierto el supermercado?",
        "¿qué tengo pendiente hoy?",
        "recuérdame abrir la ventana a las 8",
        "¿qué dice la noticia de hoy?",
    ],
)
def test_other_turns_do_not_match(text: str) -> None:
    assert asks_about_desktop(text) is False
