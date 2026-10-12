"""Narrow postconditions checked against observed URLs, never model prose."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from jarvis_core.router.modality import _fold
from jarvis_core.router.turn_intent import TurnIntent


def same_url(first: str, second: str) -> bool:
    return first.rstrip("/") == second.rstrip("/")


def verifiable_search(intent: TurnIntent) -> bool:
    """True when a search adapter can check the requested query in the observed URL."""
    return bool(intent.query) and (intent.search_site == "youtube" or bool(intent.expected_url))


def search_matches(intent: TurnIntent, observed_url: str) -> bool:
    if not intent.query:
        return False
    location = urlparse(observed_url)
    if location.scheme not in {"https", "http"}:
        return False
    if intent.search_site == "youtube":
        if location.hostname not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
            return False
        if location.path != "/results":
            return False
        values = parse_qs(location.query).get("search_query", [])
    elif intent.expected_url:
        expected = urlparse(intent.expected_url)
        if (location.scheme, location.netloc) != (expected.scheme, expected.netloc):
            return False
        if location.path not in {"/search", "/results"}:
            return False
        query = parse_qs(location.query)
        values = query.get("q", query.get("search_query", []))
    else:
        # Gmail fragments and arbitrary websites need explicit adapters.
        return False
    return len(values) == 1 and _fold(values[0]).strip() == intent.query
