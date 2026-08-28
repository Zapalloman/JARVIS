"""Tests for the opencode CLI agent runner.

Covers the anti-hallucination contract:
- NO_DATA sentinel detection from arbitrary opencode output.
- Defensive failure modes (missing binary, timeout, OS error) all collapse
  to NO_DATA so the orchestrator can branch on a single condition.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from jarvis_core.tools.cli_agent import (
    NO_DATA,
    _extract_answer,
    run_opencode,
)

# ── _extract_answer ─────────────────────────────────────────────────────


def test_extract_returns_last_prose_line() -> None:
    raw = (
        "\x1b[0m\n"
        "> build · gemini-3.1-pro-preview\n"
        "\x1b[0m\n"
        '$ curl -s "https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT"\n'
        '{"symbol":"BTCUSDT","price":"76500.00"}\n'
        "\n"
        "The current price of Bitcoin is $76,500 USD.\n"
    )
    assert _extract_answer(raw) == "The current price of Bitcoin is $76,500 USD."


def test_extract_detects_no_data_on_own_line() -> None:
    raw = "$ curl -s https://wttr.in/Santiago\n" "curl: (6) Could not resolve host\n" "NO_DATA\n"
    assert _extract_answer(raw) is NO_DATA


def test_extract_detects_no_data_embedded_in_prose() -> None:
    raw = (
        "$ curl -s https://example.com\n"
        "I tried multiple sources but could not fetch the data. NO_DATA\n"
    )
    assert _extract_answer(raw) is NO_DATA


def test_extract_no_data_takes_priority_over_last_line() -> None:
    """If NO_DATA appears anywhere, that wins — never let a stray prose line
    override a failure signal."""
    raw = (
        "Attempting fetch...\n"
        "NO_DATA\n"
        "(falling back to general knowledge: Bitcoin is around $50,000)\n"
    )
    assert _extract_answer(raw) is NO_DATA


# ── run_opencode ────────────────────────────────────────────────────────


async def test_run_opencode_returns_no_data_when_binary_missing() -> None:
    with patch("jarvis_core.tools.cli_agent.shutil.which", return_value=None):
        result = await run_opencode("anything")
    assert result is NO_DATA


async def test_run_opencode_returns_no_data_on_timeout(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Force a timeout by patching wait_for to raise."""
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.shutil.which",
        lambda _name: "/usr/bin/opencode",
    )

    class _FakeProc:
        async def communicate(self) -> tuple[bytes, bytes]:
            return b"", b""

        def kill(self) -> None:
            pass

    async def _fake_exec(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        return _FakeProc()

    async def _fake_wait_for(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise TimeoutError

    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.create_subprocess_exec",
        _fake_exec,
    )
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.wait_for",
        _fake_wait_for,
    )

    result = await run_opencode("anything", deadline=0.01)
    assert result is NO_DATA


async def test_run_opencode_returns_no_data_on_os_error(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.shutil.which",
        lambda _name: "/usr/bin/opencode",
    )

    async def _fake_exec(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        raise OSError("no such file")

    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.create_subprocess_exec",
        _fake_exec,
    )
    result = await run_opencode("anything")
    assert result is NO_DATA


async def test_run_opencode_wraps_query_with_directive(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The user query must be wrapped with the anti-hallucination directive
    before being passed to opencode."""
    captured: dict[str, str] = {}

    monkeypatch.delenv("JARVIS_OPENCODE_MODEL", raising=False)
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.shutil.which",
        lambda _name: "/usr/bin/opencode",
    )

    class _FakeProc:
        async def communicate(self) -> tuple[bytes, bytes]:
            return b"Bitcoin is at $76,500 USD.\n", b""

        def kill(self) -> None:
            pass

    async def _fake_exec(*args, **_kwargs):  # type: ignore[no-untyped-def]
        captured["passed_arg"] = args[2]
        return _FakeProc()

    async def _fake_wait_for(coro, timeout):  # type: ignore[no-untyped-def]  # noqa: ASYNC109
        return await coro

    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.create_subprocess_exec",
        _fake_exec,
    )
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.wait_for",
        _fake_wait_for,
    )

    result = await run_opencode("precio del bitcoin", timezone="America/Santiago")
    assert result == "Bitcoin is at $76,500 USD."
    # Directive must be present, plus the original query embedded in it.
    assert "REQUIRED" in captured["passed_arg"]
    assert "NO_DATA" in captured["passed_arg"]
    assert "precio del bitcoin" in captured["passed_arg"]
    # Timezone context must be embedded so opencode can disambiguate places.
    assert "America/Santiago" in captured["passed_arg"]


async def test_run_opencode_handles_missing_timezone(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Without a timezone, the directive still ships but with a 'none' marker."""
    captured: dict[str, str] = {}

    monkeypatch.delenv("JARVIS_OPENCODE_MODEL", raising=False)
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.shutil.which",
        lambda _name: "/usr/bin/opencode",
    )

    class _FakeProc:
        async def communicate(self) -> tuple[bytes, bytes]:
            return b"answer\n", b""

        def kill(self) -> None:
            pass

    async def _fake_exec(*args, **_kwargs):  # type: ignore[no-untyped-def]
        captured["passed_arg"] = args[2]
        return _FakeProc()

    async def _fake_wait_for(coro, timeout):  # type: ignore[no-untyped-def]  # noqa: ASYNC109
        return await coro

    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.create_subprocess_exec",
        _fake_exec,
    )
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.wait_for",
        _fake_wait_for,
    )

    await run_opencode("anything")
    assert "(none provided)" in captured["passed_arg"]


async def test_run_opencode_pins_model_from_env(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """KI-30: JARVIS_OPENCODE_MODEL pins the opencode model via `-m` so the
    latency A/B doesn't depend on opencode's own unpinned default."""
    captured: dict[str, tuple[str, ...]] = {}

    monkeypatch.setenv("JARVIS_OPENCODE_MODEL", "opencode/minimax-m3")
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.shutil.which",
        lambda _name: "/usr/bin/opencode",
    )

    class _FakeProc:
        async def communicate(self) -> tuple[bytes, bytes]:
            return b"answer\n", b""

        def kill(self) -> None:
            pass

    async def _fake_exec(*args, **_kwargs):  # type: ignore[no-untyped-def]
        captured["argv"] = args
        return _FakeProc()

    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.create_subprocess_exec",
        _fake_exec,
    )

    await run_opencode("anything")
    argv = captured["argv"]
    assert argv[1] == "run"
    assert argv[2] == "-m"
    assert argv[3] == "opencode/minimax-m3"
    assert "anything" in argv[4]


async def test_run_opencode_tier_model_passes_dash_m(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Router v2: the execution-tier model (from difficulty) is passed as `-m`."""
    captured: dict[str, tuple[str, ...]] = {}

    monkeypatch.delenv("JARVIS_OPENCODE_MODEL", raising=False)
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.shutil.which",
        lambda _name: "/usr/bin/opencode",
    )

    class _FakeProc:
        async def communicate(self) -> tuple[bytes, bytes]:
            return b"answer\n", b""

        def kill(self) -> None:
            pass

    async def _fake_exec(*args, **_kwargs):  # type: ignore[no-untyped-def]
        captured["argv"] = args
        return _FakeProc()

    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.create_subprocess_exec",
        _fake_exec,
    )

    await run_opencode("anything", model="kimi-k2.6")
    argv = captured["argv"]
    assert argv[2] == "-m"
    assert argv[3] == "kimi-k2.6"


async def test_run_opencode_env_model_beats_tier(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """Manual JARVIS_OPENCODE_MODEL pin wins over the Router v2 tier model."""
    captured: dict[str, tuple[str, ...]] = {}

    monkeypatch.setenv("JARVIS_OPENCODE_MODEL", "opencode/minimax-m3")
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.shutil.which",
        lambda _name: "/usr/bin/opencode",
    )

    class _FakeProc:
        async def communicate(self) -> tuple[bytes, bytes]:
            return b"answer\n", b""

        def kill(self) -> None:
            pass

    async def _fake_exec(*args, **_kwargs):  # type: ignore[no-untyped-def]
        captured["argv"] = args
        return _FakeProc()

    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.create_subprocess_exec",
        _fake_exec,
    )

    await run_opencode("anything", model="kimi-k2.6")
    argv = captured["argv"]
    assert argv[3] == "opencode/minimax-m3"


async def test_run_opencode_deadline_env_invalid_falls_back(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A malformed JARVIS_OPENCODE_DEADLINE must not crash the realtime path."""
    captured: dict[str, float] = {}

    monkeypatch.setenv("JARVIS_OPENCODE_DEADLINE", "not-a-number")
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.shutil.which",
        lambda _name: "/usr/bin/opencode",
    )

    class _FakeProc:
        async def communicate(self) -> tuple[bytes, bytes]:
            return b"answer\n", b""

        def kill(self) -> None:
            pass

    async def _fake_exec(*_args, **_kwargs):  # type: ignore[no-untyped-def]
        return _FakeProc()

    async def _fake_wait_for(coro, timeout):  # type: ignore[no-untyped-def]  # noqa: ASYNC109
        captured["timeout"] = timeout
        return await coro

    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.create_subprocess_exec",
        _fake_exec,
    )
    monkeypatch.setattr(
        "jarvis_core.tools.cli_agent.asyncio.wait_for",
        _fake_wait_for,
    )

    result = await run_opencode("anything")
    assert result == "answer"
    assert captured["timeout"] == 90.0


@pytest.mark.skipif(True, reason="live opencode integration — enable manually for smoke testing")
async def test_run_opencode_live_btc_price() -> None:
    """Live smoke test (skip by default): opencode actually queries an API
    and returns a real BTC price string. Run with `-k live_btc_price` and
    `--no-skip` to verify the integration end-to-end."""
    result = await run_opencode("dame el precio actual del Bitcoin en USD")
    assert result is not NO_DATA
    assert any(token in result.lower() for token in ("bitcoin", "btc", "$"))
