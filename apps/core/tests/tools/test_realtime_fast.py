"""Tests for the KI-30 realtime fast path (direct APIs, opencode fallback)."""

from __future__ import annotations

import httpx
import pytest
import respx

from jarvis_core.tools.realtime_fast import try_fast_lookup

# ── routing: what hits the fast path and what falls through ───────────────────


async def test_unrelated_query_misses() -> None:
    assert await try_fast_lookup("resume mis correos de hoy") is None


async def test_coin_word_without_price_intent_misses() -> None:
    # "háblame de bitcoin" is a chat/lookup for the agent, not a price check.
    assert await try_fast_lookup("háblame de la historia de bitcoin") is None


async def test_kill_switch_disables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_REALTIME_FASTPATH", "0")
    assert await try_fast_lookup("precio del bitcoin") is None


# ── crypto ─────────────────────────────────────────────────────────────────────


@respx.mock
async def test_bitcoin_price_es() -> None:
    respx.get("https://api.coingecko.com/api/v3/simple/price").respond(
        json={"bitcoin": {"usd": 62153.42}}
    )
    out = await try_fast_lookup("¿cuál es el precio actual del bitcoin?")
    assert out is not None
    assert "Bitcoin: $62,153.42 USD" in out
    assert "CoinGecko" in out


@respx.mock
async def test_eth_ticker_price_en() -> None:
    respx.get("https://api.coingecko.com/api/v3/simple/price").respond(
        json={"ethereum": {"usd": 3120.5}}
    )
    out = await try_fast_lookup("how much is ETH worth right now?")
    assert out is not None
    assert "Ethereum: $3,120.50 USD" in out


@respx.mock
async def test_crypto_api_failure_falls_back() -> None:
    respx.get("https://api.coingecko.com/api/v3/simple/price").respond(status_code=429)
    assert await try_fast_lookup("precio del bitcoin") is None


@respx.mock
async def test_crypto_timeout_falls_back() -> None:
    respx.get("https://api.coingecko.com/api/v3/simple/price").mock(
        side_effect=httpx.ConnectTimeout("slow")
    )
    assert await try_fast_lookup("precio del bitcoin") is None


# ── weather ────────────────────────────────────────────────────────────────────

_GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
_FC_URL = "https://api.open-meteo.com/v1/forecast"

# Two Santiagos across hemispheres — the classic disambiguation trap.
_GEO_JSON = {
    "results": [
        {
            "name": "Santiago",
            "country": "República Dominicana",
            "latitude": 19.45,
            "longitude": -70.7,
            "timezone": "America/Santo_Domingo",
        },
        {
            "name": "Santiago",
            "country": "Chile",
            "latitude": -33.46,
            "longitude": -70.65,
            "timezone": "America/Santiago",
        },
    ]
}
_FC_JSON = {"current": {"temperature_2m": 6.4, "apparent_temperature": 4.2, "weather_code": 45}}


@respx.mock
async def test_weather_with_city_in_query() -> None:
    respx.get(_GEO_URL).respond(json=_GEO_JSON)
    respx.get(_FC_URL).respond(json=_FC_JSON)
    out = await try_fast_lookup("¿qué temperatura hace en Santiago?")
    assert out is not None
    # No timezone to disambiguate → first geocoding hit.
    assert out.startswith("Santiago, República Dominicana: 6°C, niebla")
    assert "sensación 4°C" in out


@respx.mock
async def test_weather_owner_timezone_disambiguates_city() -> None:
    """'Santiago' matches cities in several countries; the owner's timezone
    must pick the right one (the Santiago-de-España class of bug)."""
    respx.get(_GEO_URL).respond(json=_GEO_JSON)
    fc_route = respx.get(_FC_URL).respond(json=_FC_JSON)
    out = await try_fast_lookup("clima en Santiago", timezone="America/Santiago")
    assert out is not None
    assert out.startswith("Santiago, Chile")
    assert "latitude=-33.46" in str(fc_route.calls[0].request.url)


@respx.mock
async def test_weather_city_from_timezone_when_unnamed() -> None:
    respx.get(_GEO_URL).respond(json=_GEO_JSON)
    respx.get(_FC_URL).respond(json=_FC_JSON)
    out = await try_fast_lookup("¿qué temperatura hace?", timezone="America/Santiago")
    assert out is not None
    assert out.startswith("Santiago, Chile: 6°C")


async def test_weather_without_city_or_timezone_misses() -> None:
    assert await try_fast_lookup("what's the weather like?") is None


@respx.mock
async def test_weather_no_geocoding_results_falls_back() -> None:
    respx.get(_GEO_URL).respond(json={"results": []})
    assert await try_fast_lookup("clima en Xyzzyville") is None


@respx.mock
async def test_weather_api_failure_falls_back() -> None:
    respx.get(_GEO_URL).respond(status_code=503)
    assert await try_fast_lookup("clima en Santiago") is None
