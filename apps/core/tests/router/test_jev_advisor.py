"""Jev shadow advisor: payload privacy, parsing, mapping and fire-and-forget logging."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from typing import Any

import httpx
import pytest

from jarvis_core.router.jev_advisor import (
    OPENROUTER_BASE_URL,
    OPERATIONS,
    JevAdvisor,
    JevEndpoint,
    RoutingShadow,
    TurnState,
    build_payload,
    build_routing_shadow,
    current_labels,
    parse_response,
    resolve_jev_endpoint,
)

_ANSWER = {
    "model": "jev-1.13.0",
    "answers": {
        "operation": {
            "type": "choice",
            "choice": "browser_inspect",
            "confidence": 0.81,
            "probabilities": {"browser_inspect": 0.9, "chat": 0.1},
        },
        "negated": {"type": "noul", "noul": 0.02},
        "reference": {"type": "noul", "noul": 0.1},
        "personal": {"type": "noul", "noul": 0.97},
    },
    "usage": {"input_tokens": 420, "output_tokens": 50},
}


def _advisor(handler: Any) -> JevAdvisor:
    return JevAdvisor("test-key", client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_payload_sends_only_redacted_utterance_and_booleans() -> None:
    payload = build_payload("escríbele a ana.perez@example.com", TurnState(browser_page_open=True))
    assert payload["model"] == "jev-1.13.0"
    assert set(payload["state"]) == {"owner_request", "browser_page_open", "item_selected"}
    assert "ana.perez@example.com" not in json.dumps(payload)
    assert payload["state"]["browser_page_open"] is True
    assert set(payload["questions"]) == {"operation", "negated", "reference", "personal"}
    assert payload["questions"]["operation"]["criteria"] == OPERATIONS


def test_parse_response_reads_typed_answers() -> None:
    d = parse_response(_ANSWER)
    assert d.operation == "browser_inspect"
    assert d.operation_confidence == 0.81
    assert d.negated == 0.02
    assert d.personal == 0.97
    assert d.input_tokens == 420


def test_parse_response_rejects_unknown_choice() -> None:
    bad = {"answers": {"operation": {"choice": "launch_missiles"}}}
    assert parse_response(bad).operation is None


async def test_advisor_posts_with_bearer_and_parses() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["url"] = str(request.url)
        return httpx.Response(200, json=_ANSWER)

    d = await _advisor(handler).decide("¿cuál es mi último correo?", TurnState())
    assert seen["auth"] == "Bearer test-key"
    assert seen["url"] == "https://api.typesafe.ai/v1/systemone"
    assert d.operation == "browser_inspect"
    assert d.error is None
    assert d.latency_ms is not None


async def test_advisor_reports_errors_instead_of_raising() -> None:
    d = await _advisor(lambda r: httpx.Response(429, json={})).decide("hola", TurnState())
    assert d.operation is None
    assert d.error == "HTTPStatusError"


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"memory": True, "turn_operation": "chat"}, ("memory", False)),
        ({"turn_operation": "blocked"}, ("chat", True)),
        ({"turn_operation": "inspect"}, ("browser_inspect", False)),
        ({"turn_operation": "browse", "has_query": True}, ("browser_search", False)),
        ({"turn_operation": "browse"}, ("browser_open", False)),
        ({"turn_operation": "chat", "needs_realtime": True}, ("realtime", False)),
        ({"turn_operation": "chat", "needs_action_tool": True}, ("action", False)),
        ({"turn_operation": "chat"}, ("chat", False)),
    ],
)
def test_current_labels_mapping(kwargs: dict[str, Any], expected: tuple[str, bool]) -> None:
    base = {
        "memory": False,
        "has_query": False,
        "needs_action_tool": False,
        "needs_realtime": False,
    }
    labels = current_labels(**(base | kwargs))
    assert (labels["operation"], labels["negated"]) == expected


async def test_shadow_appends_private_jsonl(tmp_path: Path) -> None:
    log = tmp_path / "data" / "jev_shadow.jsonl"
    shadow = RoutingShadow(_advisor(lambda r: httpx.Response(200, json=_ANSWER)), log)
    shadow.observe("revisa mi correo", TurnState(), {"operation": "browser_open"}, session_id="s1")
    await shadow.drain()
    row = json.loads(log.read_text().strip())
    assert row["current"]["operation"] == "browser_open"
    assert row["jev"]["operation"] == "browser_inspect"
    assert stat.S_IMODE(log.stat().st_mode) == 0o600


async def test_shadow_skips_biometric_turns(tmp_path: Path) -> None:
    calls: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_ANSWER)

    log = tmp_path / "s.jsonl"
    shadow = RoutingShadow(_advisor(handler), log)
    shadow.observe("x", TurnState(), {}, session_id="s", biometric=True)
    await shadow.drain()
    assert calls == []
    assert not log.exists()


def test_build_routing_shadow_requires_flag_and_key(tmp_path: Path) -> None:
    log = tmp_path / "s.jsonl"
    endpoint = JevEndpoint("k", "https://example.test/systemone", "jev-1.13.0")
    assert build_routing_shadow(enabled=False, endpoint=endpoint, log_path=log) is None
    assert build_routing_shadow(enabled=True, endpoint=None, log_path=log) is None
    assert build_routing_shadow(enabled=True, endpoint=endpoint, log_path=log) is not None


def test_resolve_endpoint_prefers_typesafe_then_openrouter() -> None:
    direct = resolve_jev_endpoint("ts-key", "or-key")
    assert direct is not None
    assert (direct.api_key, direct.model) == ("ts-key", "jev-1.13.0")
    via_or = resolve_jev_endpoint(None, "or-key")
    assert via_or == JevEndpoint("or-key", OPENROUTER_BASE_URL, "typesafe/jev-1.13")
    assert resolve_jev_endpoint(None, None) is None


async def test_advisor_uses_openrouter_endpoint_and_model() -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["model"] = json.loads(request.content)["model"]
        return httpx.Response(200, json=_ANSWER)

    advisor = JevAdvisor(
        "or-key",
        base_url=OPENROUTER_BASE_URL,
        model="typesafe/jev-1.13",
        client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    d = await advisor.decide("abre mi correo", TurnState())
    assert seen == {"url": OPENROUTER_BASE_URL, "model": "typesafe/jev-1.13"}
    assert d.operation == "browser_inspect"


# ── Live routing ───────────────────────────────────────────────────────


def _answer(operation: str, confidence: float, negated: float = 0.02) -> dict[str, Any]:
    data = json.loads(json.dumps(_ANSWER))
    data["answers"]["operation"].update(choice=operation, confidence=confidence)
    data["answers"]["negated"]["noul"] = negated
    return data


async def test_router_uses_confident_decision_and_caches_per_turn() -> None:
    from jarvis_core.router.jev_advisor import JevRouter

    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_answer("browser_inspect", 0.8))

    router = JevRouter(advisor=_advisor(handler))
    first = await router.decide("revisa mi canvas", TurnState(), session_id="s")
    again = await router.decide("revisa mi canvas", TurnState(), session_id="s")
    assert first is not None
    assert again is first
    assert len(calls) == 1
    assert JevRouter.wants_browser(first)
    await router.aclose()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json=_answer("browser_open", 0.3)),
        httpx.Response(500),
        httpx.Response(200, json={"answers": {}}),
    ],
)
async def test_router_falls_back_on_low_confidence_or_error(response: httpx.Response) -> None:
    from jarvis_core.router.jev_advisor import JevRouter

    router = JevRouter(advisor=_advisor(lambda _: response))
    assert await router.decide("pon música", TurnState(), session_id="s") is None
    await router.aclose()


def test_build_jev_router_needs_flag_and_key() -> None:
    from jarvis_core.router.jev_advisor import build_jev_router

    endpoint = JevEndpoint("k", OPENROUTER_BASE_URL, "typesafe/jev-1.13")
    assert build_jev_router(enabled=False, endpoint=endpoint) is None
    assert build_jev_router(enabled=True, endpoint=None) is None
    router = build_jev_router(enabled=True, endpoint=endpoint, min_confidence=0.6)
    assert router is not None
    assert router.min_confidence == 0.6


@pytest.mark.parametrize(
    ("operation", "tools"),
    [("documents", True), ("action", True), ("chat", False), ("browser_open", False)],
)
def test_wants_tools_only_for_non_browser_tool_operations(operation: str, tools: bool) -> None:
    from jarvis_core.router.jev_advisor import JevRouter

    assert JevRouter.wants_tools(parse_response(_answer(operation, 0.9))) is tools


async def test_router_pauses_after_a_rejected_key() -> None:
    from jarvis_core.router.jev_advisor import JevRouter

    calls = []
    now = [100.0]

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(401, json={"error": {"message": "User not found."}})

    router = JevRouter(advisor=_advisor(handler), clock=lambda: now[0])
    assert await router.decide("hola", TurnState(), session_id="s") is None
    assert await router.decide("te amo", TurnState(), session_id="s") is None
    assert len(calls) == 1  # paused: no failing round-trip before every turn
    now[0] += router.auth_pause_s + 1
    assert await router.decide("gracias", TurnState(), session_id="s") is None
    assert len(calls) == 2
    await router.aclose()


async def test_router_pauses_briefly_after_repeated_errors_then_recovers() -> None:
    from jarvis_core.router.jev_advisor import JevRouter

    responses = [httpx.Response(500), httpx.Response(500)]
    now = [0.0]

    def handler(request: httpx.Request) -> httpx.Response:
        return (
            responses.pop(0)
            if responses
            else httpx.Response(200, json=_answer("browser_open", 0.9))
        )

    router = JevRouter(advisor=_advisor(handler), clock=lambda: now[0])
    assert await router.decide("a", TurnState(), session_id="s") is None
    assert await router.decide("b", TurnState(), session_id="s") is None
    assert await router.decide("c", TurnState(), session_id="s") is None  # paused
    now[0] += router.error_pause_s + 1
    decision = await router.decide("abre youtube", TurnState(), session_id="s")
    assert decision is not None
    assert JevRouter.wants_browser(decision)
    await router.aclose()


def test_resolve_endpoint_uses_opencode_go_before_openrouter() -> None:
    from jarvis_core.router.jev_advisor import OPENCODE_BASE_URL

    via_go = resolve_jev_endpoint(None, "or-key", "go-key")
    assert via_go == JevEndpoint("go-key", OPENCODE_BASE_URL, "jev-1.16")
    direct = resolve_jev_endpoint("ts-key", "or-key", "go-key")
    assert direct is not None
    assert direct.api_key == "ts-key"


async def test_advisor_sends_an_opencode_session_header() -> None:
    from jarvis_core.router.jev_advisor import OPENCODE_BASE_URL

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=_ANSWER)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    advisor = JevAdvisor("go-key", base_url=OPENCODE_BASE_URL, model="jev-1.16", client=client)
    await advisor.decide("abre mi correo", TurnState())
    assert seen[0].headers["authorization"] == "Bearer go-key"
    assert seen[0].headers["x-opencode-session"].startswith("jarvis-jev-")
    await advisor.aclose()


async def test_concurrent_decisions_for_one_turn_share_a_call() -> None:
    import asyncio

    from jarvis_core.router.jev_advisor import JevRouter

    calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        await asyncio.sleep(0.01)
        return httpx.Response(200, json=_answer("chat", 0.9))

    router = JevRouter(advisor=_advisor(handler))
    first, second = await asyncio.gather(
        router.decide("te amo", TurnState(), session_id="s"),
        router.decide("te amo", TurnState(), session_id="s"),
    )
    assert first is second
    assert len(calls) == 1
    await router.aclose()
