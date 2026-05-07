"""Tests for the chunked_render helper."""

from __future__ import annotations

from jarvis_tui.render import chunked_render


async def _collect(text: str, *, delay: float = 0.0) -> str:
    parts: list[str] = []
    async for chunk in chunked_render(text, delay=delay):
        parts.append(chunk)
    return "".join(parts)


async def test_empty_string_yields_nothing() -> None:
    parts: list[str] = []
    async for chunk in chunked_render("", delay=0.0):
        parts.append(chunk)
    assert parts == []


async def test_single_word() -> None:
    result = await _collect("hola", delay=0.0)
    assert result == "hola"


async def test_multiple_words_reconstructed() -> None:
    text = "al tiro, señor"
    result = await _collect(text, delay=0.0)
    assert result == text


async def test_leading_space_preserved() -> None:
    text = "hola mundo"
    chunks: list[str] = []
    async for chunk in chunked_render(text, delay=0.0):
        chunks.append(chunk)
    # First chunk has no leading space; subsequent ones do.
    assert chunks[0] == "hola"
    assert chunks[1] == " mundo"


async def test_multiline_text() -> None:
    text = "línea uno\nlínea dos"
    result = await _collect(text, delay=0.0)
    assert result == text


async def test_zero_delay_runs_fast() -> None:
    import time

    start = time.monotonic()
    await _collect("a b c d e f g h i j", delay=0.0)
    elapsed = time.monotonic() - start
    # With zero delay the loop should finish in well under 0.1 s.
    assert elapsed < 0.1
