"""Which owner turns read coursework through Canvas instead of the browser."""

from __future__ import annotations

import pytest

from jarvis_core.router.coursework import asks_about_coursework


@pytest.mark.parametrize(
    "text",
    [
        "¿Qué tengo pendiente en Canvas?",
        "¿qué tareas tengo esta semana?",
        "mis notas del ramo de cálculo",
        "¿cuándo es la próxima prueba del curso de física?",
        "¿qué ramos tengo?",
        "¿ya entregué la tarea 2 de Canvas?",
        "¿hay anuncios nuevos en mis cursos?",
        "muéstrame el programa del curso de redes",
        "what grades do I have in my courses?",
    ],
)
def test_reads_coursework(text: str) -> None:
    assert asks_about_coursework(text)


@pytest.mark.parametrize(
    "text",
    [
        "abre Canvas",
        "entrega la tarea en Canvas",
        "sube el informe a Canvas",
        "responde el anuncio del curso",
        "conecta mi Canvas",
        "dibuja un círculo en un canvas de HTML",
        "toma nota: comprar pan",
        "recuérdame cada domingo a las 9 revisar Canvas",
        "programa una reunión del curso",
        "¿qué cursos de inglés me recomiendas?",
        "hola",
    ],
)
def test_leaves_the_rest_alone(text: str) -> None:
    assert not asks_about_coursework(text)
