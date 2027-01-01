"""Tool contract.

A `Tool` is the unit the dispatcher executes. It carries a Pydantic schema so
arguments are validated at the boundary, a sensitivity tag that gates whether
a confirmation is required, and an `async execute(args, ctx)` that does the
actual work.

Three sensitivity levels (per CLAUDE.md "tools sensibles requieren
confirmación humana"):

- `safe`:      runs unconfirmed. Read-only / no side effects (e.g. clock,
               memory recall, weather lookup).
- `confirm`:   needs human consent each time. Side-effecting but recoverable
               (e.g. send draft email, create calendar event, run a known
               benign command).
- `dangerous`: needs human consent each time AND explicit acknowledgement;
               irrecoverable or expensive (e.g. delete files, spend money,
               push code, call an external API with non-trivial blast radius).

`ToolContext` carries optional dependencies the tool may need — memory
manager, session id, who initiated the call. **Initiator** is intentionally
not just `"user"`: Phase 2.6 (ambient mode) registers tools that may be
triggered by transcript-driven summaries; the dispatcher needs to record
*how* the call originated so audit can reason about it later. Per ADR 0011
(anti-prompt-injection), `initiator="ambient"` calls require even stricter
consent treatment than user-initiated ones — the dispatcher enforces this.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel

Sensitivity = Literal["safe", "confirm", "dangerous"]
Initiator = Literal["user", "ambient", "agent"]


@dataclass
class ToolContext:
    """Per-call context the dispatcher hands to `Tool.execute`.

    All fields are optional; a tool that only needs `args` can ignore the
    context entirely. Tools that depend on a field (e.g. `recall` needs
    `memory`) should raise `ToolError` early when it's missing rather than
    crashing mid-execute.
    """

    session_id: str | None = None
    memory: Any | None = None  # MemoryManager — typed Any to avoid an import cycle
    initiator: Initiator = "user"
    extras: dict[str, Any] = field(default_factory=dict)


class Tool[ArgsT: BaseModel, ResultT](ABC):
    """Abstract base for an executable capability.

    Subclasses set the four class attributes (`name`, `description`,
    `args_schema`, `sensitivity`) and implement `execute`. Keep `name`
    snake_case and globally unique within the dispatcher; the registry
    refuses duplicates.
    """

    name: str
    description: str
    args_schema: type[ArgsT]
    sensitivity: Sensitivity
    # True: every call asks again, even for `confirm` (no session consent cache).
    per_call_consent: bool = False

    def sensitivity_for(self, args: ArgsT, ctx: ToolContext) -> Sensitivity:
        """Sensitivity of this call. Override when it depends on the arguments
        (e.g. a click on "Enviar" is dangerous, a click on "Negrita" is not)."""
        del args, ctx
        return self.sensitivity

    def describe_call(self, args: ArgsT, ctx: ToolContext) -> str | None:
        """Plain-words summary shown in the confirmation ("Clic en 'Enviar' en Mail")."""
        del args, ctx
        return None

    @abstractmethod
    async def execute(self, args: ArgsT, ctx: ToolContext) -> ResultT:
        """Run the tool. The dispatcher has already validated `args` against
        `args_schema` and (for `confirm`/`dangerous` tools) confirmed consent.
        """


# ── Errors ──────────────────────────────────────────────────────────────


class ToolError(RuntimeError):
    """Base class for dispatcher-surfaced tool errors."""


class ToolNotFoundError(ToolError):
    """No tool registered under that name."""


class ToolValidationError(ToolError):
    """Args did not validate against `args_schema`. Carries the Pydantic
    error as `__cause__` for callers that want detail."""


class ToolConsentDeniedError(ToolError):
    """A `confirm`/`dangerous` tool was invoked without consent and either
    no `ConfirmationProvider` was registered or it returned False."""


class ToolDuplicateError(ToolError):
    """A tool with this `name` is already registered in the dispatcher."""


# ── Confirmation protocol ───────────────────────────────────────────────

# An async callable. The dispatcher invokes it for `confirm` tools when the
# caller did not supply `consent_granted=True`. Implementations: a CLI
# prompt for now; a TUI modal in Phase 1.7; a client-side push in Phase 4.
ConfirmationProvider = Callable[["Tool[Any, Any]", BaseModel, ToolContext], Awaitable[bool]]
