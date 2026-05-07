"""Chunked render — simulate token-by-token streaming from a full response.

The LLMProvider contract returns a complete ChatResponse. This module
splits the response into word-level chunks and yields them with a small
delay so the TUI can display a streaming-like animation without needing
a true streaming provider yet.

The delay is calibrated to feel natural at ~50-80 wpm reading speed.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

# Seconds between words. 0.04 ≈ 25 words/s, which feels like fast streaming.
_WORD_DELAY = 0.04


async def chunked_render(text: str, *, delay: float = _WORD_DELAY) -> AsyncIterator[str]:
    """Yield words one by one with a short delay between each.

    Preserves leading/trailing spaces so the caller can concatenate chunks
    directly without worrying about word boundaries.
    """
    if not text:
        return
    # Split preserving whitespace so we can reconstruct faithfully.
    words = text.split(" ")
    for i, word in enumerate(words):
        chunk = word if i == 0 else " " + word
        yield chunk
        if delay > 0:
            await asyncio.sleep(delay)
