"""Tool registry + dispatcher.

Central entry point for executing tools. Responsibilities:

1. Hold the registry: name → Tool. Refuses duplicates.
2. Validate args against the tool's Pydantic schema before invoking it.
3. Enforce the consent gate for `confirm` / `dangerous` tools.
4. Optionally record an audit/tool-call entry via `ToolContext.memory`.

Audit recording is best-effort: if `ctx.memory` is None or the recording
itself raises, the tool result is still returned. Tools must not be aware of
audit — that lives at the dispatcher seam exactly like router audit lives at
the router seam (`apps/core/src/jarvis_core/router/router.py`).

**Initiator policy.** Per ADR 0011, ambient-initiated tool calls (Phase 2.6)
must never bypass the consent gate. The dispatcher refuses
`initiator="ambient"` calls for `confirm`/`dangerous` tools unless
`consent_granted=True` is explicitly passed — a `ConfirmationProvider` alone
is not sufficient. For ambient mode the consent comes from the host-user's
explicit voice/hotkey invocation, never from a transcript-driven inference.
"""

from __future__ import annotations

import contextlib
import json
import time
from typing import Any

from pydantic import BaseModel, ValidationError

from jarvis_core.tools.activity import notify_tool_activity
from jarvis_core.tools.base import (
    ConfirmationProvider,
    Tool,
    ToolConsentDeniedError,
    ToolContext,
    ToolDuplicateError,
    ToolError,
    ToolNotFoundError,
    ToolValidationError,
)


class ToolDispatcher:
    """Registry + consent-aware execution."""

    def __init__(
        self,
        *,
        confirmation_provider: ConfirmationProvider | None = None,
    ) -> None:
        self._tools: dict[str, Tool[Any, Any]] = {}
        self._confirmation_provider = confirmation_provider

    # ── Registry ────────────────────────────────────────────────────

    def register(self, tool: Tool[Any, Any]) -> None:
        if tool.name in self._tools:
            raise ToolDuplicateError(f"tool {tool.name!r} already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool[Any, Any]:
        try:
            return self._tools[name]
        except KeyError as e:
            raise ToolNotFoundError(f"no tool named {name!r}") from e

    def list_tools(self) -> list[Tool[Any, Any]]:
        """Return tools in registration order."""
        return list(self._tools.values())

    # ── Dispatch ────────────────────────────────────────────────────

    async def dispatch(
        self,
        name: str,
        args: dict[str, Any] | BaseModel,
        ctx: ToolContext | None = None,
        *,
        consent_granted: bool | None = None,
    ) -> Any:
        """Validate, gate, execute.

        `consent_granted`:
          - `True`  → bypass the confirmation provider; treat as user-confirmed.
          - `False` → reject `confirm`/`dangerous` tools immediately, even
                      if a confirmation provider is wired (caller has already
                      decided "no").
          - `None`  → fall through to the confirmation provider (or reject
                      if none is configured).
        """
        tool = self.get(name)
        ctx = ctx if ctx is not None else ToolContext()

        validated = self._validate_args(tool, args)
        await self._gate(tool, validated, ctx, consent_granted)

        # After the gate so a pending/denied confirmation never reads as
        # "executing". Best-effort, same seam philosophy as audit below.
        await notify_tool_activity(tool.name)

        started = time.perf_counter()
        try:
            if name.startswith("browser_"):
                if not ctx.session_id:
                    raise ToolError("Browser tools require a conversation session_id")
                if consent_granted is False and name in {"browser_click", "browser_fill"}:
                    raise ToolConsentDeniedError("Browser effect explicitly denied")
                from jarvis_core.tools.builtins.browser.actor import get_actor

                result = await get_actor(ctx.session_id).dispatch(
                    tool,
                    validated,
                    ctx,
                    self._confirmation_provider,
                )
            else:
                result = await tool.execute(validated, ctx)
        except Exception:
            duration_ms = int((time.perf_counter() - started) * 1000)
            await self._record(
                ctx, tool, validated, result=None, status="error", duration_ms=duration_ms
            )
            raise
        duration_ms = int((time.perf_counter() - started) * 1000)
        await self._record(
            ctx, tool, validated, result=result, status="ok", duration_ms=duration_ms
        )
        return result

    # ── Internals ───────────────────────────────────────────────────

    @staticmethod
    def _validate_args(tool: Tool[Any, Any], args: dict[str, Any] | BaseModel) -> BaseModel:
        schema: type[BaseModel] = tool.args_schema
        if isinstance(args, BaseModel):
            # Already an instance — make sure it's the right schema.
            if not isinstance(args, schema):
                raise ToolValidationError(
                    f"args for {tool.name!r} must be {schema.__name__}, got {type(args).__name__}"
                )
            return args
        try:
            return schema.model_validate(args)
        except ValidationError as e:
            raise ToolValidationError(f"invalid args for {tool.name!r}: {e}") from e

    async def _gate(
        self,
        tool: Tool[Any, Any],
        args: BaseModel,
        ctx: ToolContext,
        consent_granted: bool | None,
    ) -> None:
        sensitivity = tool.sensitivity_for(args, ctx)
        if sensitivity == "safe":
            return
        # What the confirmation shows: this call's sensitivity and, when the
        # tool can say it, what it will do in plain words.
        ctx.extras["confirm_sensitivity"] = sensitivity
        summary = tool.describe_call(args, ctx)
        if summary:
            ctx.extras["confirm_summary"] = summary
        else:
            ctx.extras.pop("confirm_summary", None)
        if consent_granted is False:
            raise ToolConsentDeniedError(
                f"{sensitivity!r} tool {tool.name!r} requires consent; caller refused"
            )
        if consent_granted is True:
            return
        # consent_granted is None → consult the provider.
        # Ambient-initiated calls cannot satisfy the gate via the provider;
        # ADR 0011 demands that an ambient context (transcript / system audio)
        # never trigger a confirm-or-worse tool implicitly. Only an explicit
        # user grant (consent_granted=True) lets ambient through.
        if ctx.initiator == "ambient":
            raise ToolConsentDeniedError(
                f"{tool.sensitivity!r} tool {tool.name!r} blocked: "
                "ambient initiator requires explicit consent_granted=True"
            )
        if self._confirmation_provider is None:
            raise ToolConsentDeniedError(
                f"{tool.sensitivity!r} tool {tool.name!r} requires consent "
                "and no confirmation_provider is configured"
            )
        granted = await self._confirmation_provider(tool, args, ctx)
        if not granted:
            raise ToolConsentDeniedError(
                f"{tool.sensitivity!r} tool {tool.name!r}: confirmation provider denied"
            )

    @staticmethod
    async def _record(
        ctx: ToolContext,
        tool: Tool[Any, Any],
        args: BaseModel,
        *,
        result: Any,
        status: str,
        duration_ms: int,
    ) -> None:
        if ctx.memory is None:
            return
        recorder = getattr(ctx.memory, "record_tool_call", None)
        if recorder is None:
            return
        try:
            args_json = args.model_dump_json()
        except Exception:
            args_json = "{}"
        try:
            result_json = json.dumps(result, default=str) if result is not None else None
        except Exception:
            result_json = json.dumps({"_unserializable": str(type(result).__name__)})
        if tool.name.startswith(("browser_", "desktop_")):
            import hashlib

            args_json = json.dumps({"sha256": hashlib.sha256(args_json.encode()).hexdigest()})
            if result_json is not None:
                result_json = json.dumps(
                    {"sha256": hashlib.sha256(result_json.encode()).hexdigest()}
                )
        # Audit must not break tool execution — swallow recorder errors.
        with contextlib.suppress(Exception):
            await recorder(
                tool_name=tool.name,
                args_json=args_json,
                result_json=result_json,
                status=status,
                session_id=ctx.session_id,
                duration_ms=duration_ms,
            )


# ── A trivial confirmation provider for the CLI / tests ────────────────


async def always_grant(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
    """Confirmation provider that always grants. Useful for tests and for
    headless agent flows where the agent has its own gating logic upstream."""
    del tool, args, ctx
    return True


async def always_deny(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
    """Confirmation provider that always denies. Useful for tests."""
    del tool, args, ctx
    return False
