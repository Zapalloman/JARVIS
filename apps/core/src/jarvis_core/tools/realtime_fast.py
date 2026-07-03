"""Fast-path realtime lookups: direct public APIs instead of the opencode agent.

KI-30: delegating a realtime query to opencode boots a full agent per call —
measured floor ~6-9 s even on the fastest model, with spikes to 20-59 s. For
the most common query families (crypto prices, current weather) a direct HTTP
call answers in well under a second.

`try_fast_lookup` pattern-matches the query; on a hit it fetches from the
public API and returns a compact data string (same contract as
`run_opencode`'s answer — the orchestrator injects it and the persona model
phrases the reply). On a miss, ambiguity, HTTP failure, or timeout it returns
``None`` and the caller falls back to opencode — zero behavior change beyond
speed. Kill switch: ``JARVIS_REALTIME_FASTPATH=0`` disables it entirely.

APIs (keyless, free):
  - CoinGecko ``/simple/price`` for crypto spot prices.
  - Open-Meteo geocoding + forecast for current weather. Chosen over wttr.in
    because its geocoder returns each candidate's TIMEZONE: 'Santiago' alone
    resolved to the wrong hemisphere on wttr (the classic Santiago-de-España
    bug) — matching the owner's timezone picks the right one.
"""

from __future__ import annotations

import logging
import os
import re
import time

import httpx

_log = logging.getLogger(__name__)

_TIMEOUT_S = 4.0  # a fast path that isn't fast is a miss

# ── crypto ─────────────────────────────────────────────────────────────────

# name/ticker → CoinGecko id. Names cover ES/EN spellings as spoken.
_COINS = {
    "bitcoin": "bitcoin",
    "btc": "bitcoin",
    "ethereum": "ethereum",
    "eth": "ethereum",
    "solana": "solana",
    "sol": "solana",
    "dogecoin": "dogecoin",
    "doge": "dogecoin",
    "cardano": "cardano",
    "ada": "cardano",
    "ripple": "ripple",
    "xrp": "ripple",
    "litecoin": "litecoin",
    "monero": "monero",
}
_COIN_LABEL = {
    "bitcoin": "Bitcoin",
    "ethereum": "Ethereum",
    "solana": "Solana",
    "dogecoin": "Dogecoin",
    "cardano": "Cardano",
    "ripple": "XRP",
    "litecoin": "Litecoin",
    "monero": "Monero",
}

_PRICE_WORDS = re.compile(
    r"\b(precio|price|cotiza|cotización|vale|cuánto|cuanto|worth|how much|valor)\b",
    re.IGNORECASE,
)

# ── weather ────────────────────────────────────────────────────────────────

_WEATHER_WORDS = re.compile(
    r"\b(clima|temperatura|tiempo|weather|temperature|forecast|lluvia|rain|frío|frio|calor)\b",
    re.IGNORECASE,
)
# "en Santiago", "in New York" — city = trailing words after en/in/de.
_CITY_RE = re.compile(
    r"\b(?:en|in)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ .'-]*?)\s*\??$",
    re.IGNORECASE,
)


def _city_from_timezone(timezone: str | None) -> str | None:
    """'America/Santiago' → 'Santiago'. The owner's own city is the default
    subject of 'qué temperatura hace' with no place named."""
    if not timezone or "/" not in timezone:
        return None
    return timezone.rsplit("/", 1)[1].replace("_", " ")


async def try_fast_lookup(query: str, *, timezone: str | None = None) -> str | None:
    """Return a compact realtime data string, or None to fall back to opencode."""
    if os.getenv("JARVIS_REALTIME_FASTPATH", "1").strip().lower() in ("0", "false", "off"):
        return None

    t0 = time.monotonic()
    try:
        result = await _dispatch(query, timezone)
    except Exception as exc:  # any failure → agent fallback, never raise
        _log.info("fastpath error (%s) — falling back to opencode", exc)
        return None
    if result is not None:
        _log.info(
            "cli-agent: TIMING fastpath=%.1fs outcome=ok query=%r answer=%r",
            time.monotonic() - t0,
            query[:80],
            result[:120],
        )
    return result


async def _dispatch(query: str, timezone: str | None) -> str | None:
    words = {w.strip(".,;:¿?¡!\"'()").lower() for w in query.split()}
    coin_ids = sorted({_COINS[w] for w in words if w in _COINS})
    if coin_ids and _PRICE_WORDS.search(query):
        return await _crypto_price(coin_ids)
    if _WEATHER_WORDS.search(query):
        m = _CITY_RE.search(query.strip())
        city = m.group(1).strip() if m else _city_from_timezone(timezone)
        if city:
            return await _weather(city, timezone)
    return None


async def _crypto_price(coin_ids: list[str]) -> str | None:
    async with httpx.AsyncClient(timeout=_TIMEOUT_S) as client:
        resp = await client.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": ",".join(coin_ids), "vs_currencies": "usd"},
        )
        resp.raise_for_status()
        data = resp.json()
    parts = []
    for cid in coin_ids:
        usd = data.get(cid, {}).get("usd")
        if usd is None:
            return None
        parts.append(f"{_COIN_LABEL[cid]}: ${usd:,.2f} USD")
    return "; ".join(parts) + " (fuente: CoinGecko, ahora)"


# WMO weather codes → short Spanish description (the reformat model mirrors
# the user's language regardless — KI-39 injections anchor it).
_WMO_DESC = {
    0: "despejado",
    1: "mayormente despejado",
    2: "parcialmente nublado",
    3: "nublado",
    45: "niebla",
    48: "niebla con escarcha",
    51: "llovizna ligera",
    53: "llovizna",
    55: "llovizna densa",
    61: "lluvia ligera",
    63: "lluvia",
    65: "lluvia fuerte",
    71: "nieve ligera",
    73: "nieve",
    75: "nieve fuerte",
    80: "chubascos ligeros",
    81: "chubascos",
    82: "chubascos fuertes",
    95: "tormenta",
    96: "tormenta con granizo",
    99: "tormenta con granizo",
}


async def _weather(city: str, timezone: str | None) -> str | None:
    async with httpx.AsyncClient(timeout=_TIMEOUT_S) as client:
        geo = await client.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 5, "language": "es"},
        )
        geo.raise_for_status()
        candidates = geo.json().get("results") or []
        if not candidates:
            return None
        # 'Santiago' alone matches several cities across hemispheres; the
        # owner's timezone picks the right one when present in the list.
        place = next(
            (c for c in candidates if timezone and c.get("timezone") == timezone),
            candidates[0],
        )
        fc = await client.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "current": "temperature_2m,apparent_temperature,weather_code",
            },
        )
        fc.raise_for_status()
        current = fc.json()["current"]
    temp = round(current["temperature_2m"])
    feels = round(current["apparent_temperature"])
    desc = _WMO_DESC.get(current.get("weather_code"), "")
    desc_part = f", {desc}" if desc else ""
    feels_part = f", sensación {feels}°C" if feels != temp else ""
    label = place["name"] + (f", {place['country']}" if place.get("country") else "")
    return f"{label}: {temp}°C{desc_part}{feels_part} (fuente: Open-Meteo, ahora)"
