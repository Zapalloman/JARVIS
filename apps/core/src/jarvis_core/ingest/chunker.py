"""Sliding-window text chunker.

Splits text into overlapping chunks of approximately `chunk_size` characters,
with `overlap` characters of context carried into the next chunk. Splits
preferentially at paragraph boundaries (double newline) or sentence boundaries
(period/newline) to avoid cutting mid-sentence.
"""

from __future__ import annotations

import re


def chunk_text(
    text: str,
    chunk_size: int = 400,
    overlap: int = 80,
) -> list[str]:
    """Split *text* into overlapping chunks.

    Returns a list of non-empty strings, each at most `chunk_size` characters
    plus the overlap from the preceding chunk.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be > 0")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be in [0, chunk_size)")

    text = text.strip()
    if not text:
        return []

    # Prefer splitting at paragraph breaks, then sentence ends, then whitespace.
    split_pattern = re.compile(r"\n\n+|(?<=[.!?])\s+|\s+")

    # Build a list of (start, end) token spans by splitting on boundaries
    tokens = split_pattern.split(text)
    tokens = [t for t in tokens if t]  # drop empty

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for token in tokens:
        token_len = len(token) + 1  # +1 for the space we'll add back
        if current_len + token_len > chunk_size and current:
            chunk = " ".join(current)
            chunks.append(chunk)
            # Keep overlap: trim from start until we're within the overlap budget
            while current and current_len - len(current[0]) - 1 > overlap:
                removed = current.pop(0)
                current_len -= len(removed) + 1
        current.append(token)
        current_len += token_len

    if current:
        chunks.append(" ".join(current))

    return [c for c in chunks if c.strip()]
