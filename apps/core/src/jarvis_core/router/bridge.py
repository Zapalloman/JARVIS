"""Conversational-bridge primitives (Phase 1.4.1).

The "bridge" pattern is the design intent of Phase 1.4: every turn gets an
immediate response from a small/fast local model so the user keeps a fluid
conversation, while heavier work — when the policy picks a slower or cloud
provider — runs in the background and streams back when ready.

Surface:

- `BridgeReply` — what `Router.route_with_bridge()` returns. Carries the
  immediate response from the bridge provider, the routing decision, and an
  optional `BridgeHandle` for the background heavy call (None when no
  escalation is needed because the bridge provider IS the policy's primary).
- `BridgeHandle` — a thin lifecycle wrapper around `asyncio.Task` with
  cancellation, timeout, and subscriber callbacks. Subscribers receive a
  `BridgeOutcome` (success / failure / cancelled / timed-out).

The handle does not retain a reference to the router. Once dispatched, the
heavy work is self-contained: it knows its provider chain and audit sink and
runs to completion (or cancellation) independently of the request that spawned
it. This matches how a real session would work — the user moves on, the heavy
result arrives when it arrives.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal

from jarvis_core.llm.base import ChatResponse
from jarvis_core.router.policy import RoutingDecision

BridgeOutcomeKind = Literal["succeeded", "failed", "cancelled", "timed_out"]


@dataclass(frozen=True)
class BridgeOutcome:
    """Terminal state of a heavy call dispatched in the background."""

    kind: BridgeOutcomeKind
    response: ChatResponse | None = None
    error: BaseException | None = None
    provider_name: str | None = None


BridgeCallback = Callable[[BridgeOutcome], Awaitable[None]]


class BridgeError(RuntimeError):
    """Raised by `BridgeHandle.result()` when the heavy chain failed.

    Mirrors `RouterError` but carries the underlying cause so callers can
    distinguish background failures from synchronous routing failures.
    """


class BridgeTimeoutError(BridgeError):
    """Raised by `BridgeHandle.result()` when the heavy call timed out."""


class BridgeHandle:
    """Lifecycle wrapper around the background heavy task.

    Constructed by `Router.route_with_bridge()` once the heavy coroutine has
    been scheduled. The handle owns the task and the subscriber list. It is
    safe to call `cancel()` more than once and to `await result()` from
    multiple coroutines (each gets the same outcome).
    """

    def __init__(
        self,
        coro: Awaitable[ChatResponse],
        *,
        provider_name: str,
        timeout: float | None = None,
    ) -> None:
        self._provider_name = provider_name
        self._timeout = timeout
        self._subscribers: list[BridgeCallback] = []
        self._outcome: BridgeOutcome | None = None
        self._done_event = asyncio.Event()
        # Keep strong refs to fire-and-forget late-subscriber tasks so the
        # event loop doesn't gc them mid-flight (RUF006).
        self._late_notify_tasks: set[asyncio.Task[None]] = set()
        self._task: asyncio.Task[None] = asyncio.create_task(
            self._run(coro), name=f"bridge:{provider_name}"
        )

    @property
    def provider_name(self) -> str:
        return self._provider_name

    @property
    def done(self) -> bool:
        return self._outcome is not None

    @property
    def outcome(self) -> BridgeOutcome | None:
        """Terminal outcome once the heavy task has finished, else None."""
        return self._outcome

    def cancel(self) -> None:
        """Cancel the background task. Idempotent.

        After cancellation, `await result()` raises `asyncio.CancelledError`.
        Subscribers see a `cancelled` outcome.
        """
        if self._outcome is not None:
            return
        self._task.cancel()

    def subscribe(self, callback: BridgeCallback) -> None:
        """Register an async callback fired when the heavy task terminates.

        If the task has already completed, the callback is scheduled
        immediately on the running loop with the recorded outcome.
        """
        if self._outcome is not None:
            outcome = self._outcome

            async def _fire() -> None:
                with contextlib.suppress(BaseException):
                    await callback(outcome)

            task: asyncio.Task[None] = asyncio.create_task(_fire())
            self._late_notify_tasks.add(task)
            task.add_done_callback(self._late_notify_tasks.discard)
            return
        self._subscribers.append(callback)

    async def result(self) -> ChatResponse:
        """Await the heavy result.

        Raises:
            asyncio.CancelledError: if `cancel()` was called.
            BridgeTimeoutError: if the heavy call exceeded its timeout.
            BridgeError: if the heavy call failed for any other reason — the
                underlying exception is chained as `__cause__`.
        """
        await self._done_event.wait()
        outcome = self._outcome
        assert outcome is not None  # set before _done_event fires
        if outcome.kind == "succeeded":
            assert outcome.response is not None
            return outcome.response
        if outcome.kind == "cancelled":
            raise asyncio.CancelledError()
        if outcome.kind == "timed_out":
            raise BridgeTimeoutError(
                f"heavy call to {outcome.provider_name} exceeded timeout"
            ) from outcome.error
        # failed
        raise BridgeError(
            f"heavy call to {outcome.provider_name} failed: {outcome.error}"
        ) from outcome.error

    async def _run(self, coro: Awaitable[ChatResponse]) -> None:
        outcome: BridgeOutcome
        try:
            if self._timeout is not None:
                response = await asyncio.wait_for(coro, timeout=self._timeout)
            else:
                response = await coro
        except asyncio.CancelledError:
            outcome = BridgeOutcome(
                kind="cancelled",
                provider_name=self._provider_name,
            )
            await self._settle(outcome)
            raise
        except TimeoutError as e:
            outcome = BridgeOutcome(
                kind="timed_out",
                error=e,
                provider_name=self._provider_name,
            )
            await self._settle(outcome)
            return
        except BaseException as e:
            outcome = BridgeOutcome(
                kind="failed",
                error=e,
                provider_name=self._provider_name,
            )
            await self._settle(outcome)
            return
        outcome = BridgeOutcome(
            kind="succeeded",
            response=response,
            provider_name=self._provider_name,
        )
        await self._settle(outcome)

    async def _settle(self, outcome: BridgeOutcome) -> None:
        self._outcome = outcome
        # Notify subscribers before flipping the event so awaiters that race
        # the subscriber list see a consistent view. Subscriber failures must
        # not poison other subscribers — log-and-swallow.
        for cb in self._subscribers:
            with contextlib.suppress(BaseException):
                await cb(outcome)
        self._subscribers.clear()
        self._done_event.set()


@dataclass(frozen=True)
class BridgeReply:
    """Result of `Router.route_with_bridge()`.

    `immediate` is the synchronous reply from the bridge (fast, local) provider.
    `handle` is set when the routing decision picked a heavier provider whose
    answer is now running in the background; None when the bridge provider IS
    the policy's primary and no escalation is needed.
    """

    immediate: ChatResponse
    decision: RoutingDecision
    handle: BridgeHandle | None = None
    bridge_provider_name: str = ""
    extras: dict[str, str] = field(default_factory=dict)
