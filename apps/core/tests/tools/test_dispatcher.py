"""Tool dispatcher: registry, validation, consent gate, audit recording."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import BaseModel, Field

from jarvis_core.tools import (
    Tool,
    ToolConsentDeniedError,
    ToolContext,
    ToolDispatcher,
    ToolDuplicateError,
    ToolNotFoundError,
    ToolValidationError,
    always_deny,
    always_grant,
)

# ── Test fixtures ─────────────────────────────────────────────────────


class _EchoArgs(BaseModel):
    text: str = Field(..., min_length=1)


class _SafeEcho(Tool[_EchoArgs, str]):
    name = "safe_echo"
    description = "Echo back the input."
    args_schema = _EchoArgs
    sensitivity = "safe"

    async def execute(self, args: _EchoArgs, ctx: ToolContext) -> str:
        del ctx
        return args.text.upper()


class _ConfirmEcho(Tool[_EchoArgs, str]):
    name = "confirm_echo"
    description = "Echo back the input — needs user consent."
    args_schema = _EchoArgs
    sensitivity = "confirm"

    async def execute(self, args: _EchoArgs, ctx: ToolContext) -> str:
        del ctx
        return args.text.upper()


class _DangerousEcho(Tool[_EchoArgs, str]):
    name = "dangerous_echo"
    description = "Echo back the input — dangerous."
    args_schema = _EchoArgs
    sensitivity = "dangerous"

    async def execute(self, args: _EchoArgs, ctx: ToolContext) -> str:
        del ctx
        return args.text.upper()


class _NeedsCtx(Tool[_EchoArgs, str]):
    name = "needs_ctx"
    description = "Returns the session id from ctx."
    args_schema = _EchoArgs
    sensitivity = "safe"

    async def execute(self, args: _EchoArgs, ctx: ToolContext) -> str:
        del args
        return ctx.session_id or "no-session"


class _Boom(Tool[_EchoArgs, str]):
    name = "boom"
    description = "Always raises."
    args_schema = _EchoArgs
    sensitivity = "safe"

    async def execute(self, args: _EchoArgs, ctx: ToolContext) -> str:
        del args, ctx
        raise RuntimeError("boom")


class _FakeMemory:
    """Captures tool-call records for inspection in tests."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    async def record_tool_call(self, **kwargs: Any) -> None:
        self.records.append(kwargs)


# ── Registry ──────────────────────────────────────────────────────────


def test_register_and_get() -> None:
    d = ToolDispatcher()
    t = _SafeEcho()
    d.register(t)
    assert d.get("safe_echo") is t
    assert [x.name for x in d.list_tools()] == ["safe_echo"]


def test_register_duplicate_raises() -> None:
    d = ToolDispatcher()
    d.register(_SafeEcho())
    with pytest.raises(ToolDuplicateError):
        d.register(_SafeEcho())


async def test_get_unknown_raises() -> None:
    d = ToolDispatcher()
    with pytest.raises(ToolNotFoundError):
        await d.dispatch("nope", {"text": "x"})


# ── Args validation ───────────────────────────────────────────────────


async def test_invalid_args_raises_validation_error() -> None:
    d = ToolDispatcher()
    d.register(_SafeEcho())
    with pytest.raises(ToolValidationError):
        await d.dispatch("safe_echo", {"text": ""})  # min_length=1


async def test_args_can_be_pydantic_instance() -> None:
    d = ToolDispatcher()
    d.register(_SafeEcho())
    out = await d.dispatch("safe_echo", _EchoArgs(text="hi"))
    assert out == "HI"


async def test_pydantic_instance_of_wrong_schema_rejected() -> None:
    class Other(BaseModel):
        x: int = 1

    d = ToolDispatcher()
    d.register(_SafeEcho())
    with pytest.raises(ToolValidationError, match="must be _EchoArgs"):
        await d.dispatch("safe_echo", Other())


# ── Consent gate ──────────────────────────────────────────────────────


async def test_safe_runs_without_consent() -> None:
    d = ToolDispatcher()
    d.register(_SafeEcho())
    out = await d.dispatch("safe_echo", {"text": "hi"})
    assert out == "HI"


async def test_confirm_without_consent_or_provider_denied() -> None:
    d = ToolDispatcher()
    d.register(_ConfirmEcho())
    with pytest.raises(ToolConsentDeniedError, match="no confirmation_provider"):
        await d.dispatch("confirm_echo", {"text": "hi"})


async def test_confirm_with_explicit_consent_runs() -> None:
    d = ToolDispatcher()
    d.register(_ConfirmEcho())
    out = await d.dispatch("confirm_echo", {"text": "hi"}, consent_granted=True)
    assert out == "HI"


async def test_confirm_with_explicit_refusal_blocked() -> None:
    d = ToolDispatcher(confirmation_provider=always_grant)
    d.register(_ConfirmEcho())
    with pytest.raises(ToolConsentDeniedError, match="caller refused"):
        await d.dispatch("confirm_echo", {"text": "hi"}, consent_granted=False)


async def test_provider_grants_runs() -> None:
    d = ToolDispatcher(confirmation_provider=always_grant)
    d.register(_ConfirmEcho())
    out = await d.dispatch("confirm_echo", {"text": "hi"})
    assert out == "HI"


async def test_provider_denies_blocks() -> None:
    d = ToolDispatcher(confirmation_provider=always_deny)
    d.register(_ConfirmEcho())
    with pytest.raises(ToolConsentDeniedError, match="provider denied"):
        await d.dispatch("confirm_echo", {"text": "hi"})


async def test_dangerous_uses_same_gate_as_confirm() -> None:
    d = ToolDispatcher(confirmation_provider=always_grant)
    d.register(_DangerousEcho())
    # Provider grants → runs
    out = await d.dispatch("dangerous_echo", {"text": "hi"})
    assert out == "HI"
    # Explicit refusal still blocks
    with pytest.raises(ToolConsentDeniedError):
        await d.dispatch("dangerous_echo", {"text": "x"}, consent_granted=False)


async def test_ambient_initiator_cannot_pass_provider_gate() -> None:
    """Per ADR 0011, ambient-driven calls must not satisfy the confirm gate
    via the provider — only an explicit consent_granted=True from the user
    can let them through. Even an `always_grant` provider is not enough."""
    d = ToolDispatcher(confirmation_provider=always_grant)
    d.register(_ConfirmEcho())
    ctx = ToolContext(initiator="ambient")
    with pytest.raises(ToolConsentDeniedError, match="ambient initiator"):
        await d.dispatch("confirm_echo", {"text": "hi"}, ctx=ctx)
    # Explicit grant by the user still works.
    out = await d.dispatch("confirm_echo", {"text": "hi"}, ctx=ctx, consent_granted=True)
    assert out == "HI"


# ── Context propagation ──────────────────────────────────────────────


async def test_context_reaches_execute() -> None:
    d = ToolDispatcher()
    d.register(_NeedsCtx())
    out = await d.dispatch("needs_ctx", {"text": "ignored"}, ToolContext(session_id="abc"))
    assert out == "abc"


async def test_default_context_when_none() -> None:
    d = ToolDispatcher()
    d.register(_NeedsCtx())
    out = await d.dispatch("needs_ctx", {"text": "ignored"})
    assert out == "no-session"


# ── Audit recording ──────────────────────────────────────────────────


async def test_records_successful_call_to_memory() -> None:
    mem = _FakeMemory()
    d = ToolDispatcher()
    d.register(_SafeEcho())
    await d.dispatch(
        "safe_echo",
        {"text": "hola"},
        ToolContext(session_id="s1", memory=mem),
    )
    assert len(mem.records) == 1
    rec = mem.records[0]
    assert rec["tool_name"] == "safe_echo"
    assert rec["status"] == "ok"
    assert rec["session_id"] == "s1"
    assert "hola" in rec["args_json"]
    assert rec["result_json"] == '"HOLA"'
    assert isinstance(rec["duration_ms"], int)


async def test_records_failure_then_re_raises() -> None:
    mem = _FakeMemory()
    d = ToolDispatcher()
    d.register(_Boom())
    with pytest.raises(RuntimeError, match="boom"):
        await d.dispatch("boom", {"text": "x"}, ToolContext(memory=mem))
    assert len(mem.records) == 1
    assert mem.records[0]["status"] == "error"
    assert mem.records[0]["result_json"] is None


async def test_audit_failure_does_not_break_tool() -> None:
    """If the recorder raises, the tool result must still come through."""

    class _BadMem:
        async def record_tool_call(self, **kwargs: Any) -> None:
            raise RuntimeError("audit broken")

    d = ToolDispatcher()
    d.register(_SafeEcho())
    out = await d.dispatch("safe_echo", {"text": "x"}, ToolContext(memory=_BadMem()))
    assert out == "X"


# ── Tool-activity notifications (Phase 4.2.1) ─────────────────────────


async def test_dispatch_notifies_activity_before_execute() -> None:
    from jarvis_core.tools.activity import reset_activity_notifier, set_activity_notifier

    seen: list[str] = []

    async def _notify(name: str) -> None:
        seen.append(name)

    d = ToolDispatcher()
    d.register(_SafeEcho())
    token = set_activity_notifier(_notify)
    try:
        out = await d.dispatch("safe_echo", {"text": "hola"})
    finally:
        reset_activity_notifier(token)
    assert out == "HOLA"
    assert seen == ["safe_echo"]


async def test_denied_tool_never_notifies_activity() -> None:
    from jarvis_core.tools.activity import reset_activity_notifier, set_activity_notifier

    seen: list[str] = []

    async def _notify(name: str) -> None:
        seen.append(name)

    d = ToolDispatcher(confirmation_provider=always_deny)
    d.register(_ConfirmEcho())
    token = set_activity_notifier(_notify)
    try:
        with pytest.raises(ToolConsentDeniedError):
            await d.dispatch("confirm_echo", {"text": "hola"})
    finally:
        reset_activity_notifier(token)
    assert seen == []


async def test_activity_notifier_failure_does_not_break_tool() -> None:
    from jarvis_core.tools.activity import reset_activity_notifier, set_activity_notifier

    async def _broken(name: str) -> None:
        raise RuntimeError("notifier broken")

    d = ToolDispatcher()
    d.register(_SafeEcho())
    token = set_activity_notifier(_broken)
    try:
        out = await d.dispatch("safe_echo", {"text": "x"})
    finally:
        reset_activity_notifier(token)
    assert out == "X"


async def test_no_notifier_is_a_noop() -> None:
    d = ToolDispatcher()
    d.register(_SafeEcho())
    assert await d.dispatch("safe_echo", {"text": "x"}) == "X"
