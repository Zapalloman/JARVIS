"""Policy enforcement at the actual LLM boundary, including every tool round."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
    Usage,
)
from jarvis_core.redact.detector import detect_regex
from jarvis_core.router.classifier import Classification
from jarvis_core.router.policy import (
    PolicyError,
    ProviderChoice,
    RoutingDecision,
    _make_choice,
    decide,
)

if TYPE_CHECKING:
    from jarvis_core.router.router import Router


def context_classification(c: Classification, messages: list[ChatMessage]) -> Classification:
    """Metadata can raise sensitivity, never lower the classifier's decision."""
    sensitivities = {c.sensitivity, *(msg.sensitivity for msg in messages)}
    if "biometric" in sensitivities:
        return replace(c, sensitivity="biometric")
    if "personal-sensitive" in sensitivities or any(
        span.kind != "URL"
        for msg in messages
        for span in detect_regex(
            msg.content + " ".join(tc.arguments for tc in msg.tool_calls or [])
        )
    ):
        return replace(c, sensitivity="personal-sensitive")
    return c


class PlaceholderRestorer:
    """Restore ``[KIND_n]`` placeholders in a stream, one chunk at a time.

    Text that may be the start of a placeholder (an open ``[`` that is a prefix
    of a known key) is held until it completes or stops matching, so a
    placeholder split across chunks is never shown half-replaced.
    """

    def __init__(self, redactor: Any, reverse_map: dict[str, str]) -> None:
        self._redactor = redactor
        self._reverse = reverse_map
        self._pending = ""

    def feed(self, chunk: str) -> str:
        if not self._reverse:
            return chunk
        self._pending += chunk
        cut = len(self._pending)
        start = self._pending.rfind("[")
        if start != -1 and "]" not in self._pending[start:]:
            tail = self._pending[start:]
            if any(key.startswith(tail) for key in self._reverse):
                cut = start
        ready, self._pending = self._pending[:cut], self._pending[cut:]
        return self._redactor.reverse(ready, self._reverse) if ready else ""

    def flush(self) -> str:
        rest, self._pending = self._pending, ""
        return self._redactor.reverse(rest, self._reverse) if rest else ""


class ExecutionProvider(LLMProvider):
    """Request-scoped facade. Fallback repeats inference, never tool execution.

    Provider ownership remains in the registry. A partial stream is not retried.
    Redacted streams are restored incrementally; a placeholder split across chunks is
    held back until it is complete, so it never reaches the owner half-replaced.
    """

    def __init__(
        self,
        router: Router,
        decision: RoutingDecision,
        *,
        consent: bool,
        tools: bool = False,
        preferred: str | None = None,
    ) -> None:
        super().__init__(name=preferred or decision.primary.provider_name, default_model="")
        self.router = router
        self.decision = decision
        self.consent = consent
        self.tools = tools
        self.preferred = preferred
        self._started = False

    def _choices(self, messages: list[ChatMessage]) -> list[ProviderChoice]:
        r = self.router
        classification = context_classification(self.decision.classification, messages)
        decision = decide(
            classification, r._matrix, budget=r._budget, strict_local_for_personal=r._strict_local
        )
        names = [decision.primary.provider_name, *(c.provider_name for c in decision.fallbacks)]
        if self.tools:
            names = [*r._matrix.tools_chain, *names]
        if self.preferred:
            names = [self.preferred]
        choices = []
        for name in dict.fromkeys(names):
            meta = r._matrix.providers.get(name)
            if meta is None:
                continue
            if not meta.is_local:
                if classification.sensitivity == "biometric" or not r._budget.allows_cloud():
                    continue
                if classification.sensitivity == "personal-sensitive" and (
                    r._strict_local or not meta.zero_retention
                ):
                    continue
            choice = _make_choice(name, r._matrix, classification)
            choices.append(choice)
        if not choices:
            raise PolicyError("The requested provider is not permitted for this context")
        return choices

    def _check_consent(self, choice: ProviderChoice, messages: list[ChatMessage]) -> bool:
        from jarvis_core.router.router import ConsentRequiredError

        if choice.requires_consent and not self.consent:
            # Clients retry an entire turn on ConsentRequiredError. Once this
            # executor has started, tool effects may already exist. Skip an
            # unconsented destination instead of requesting an unsafe replay.
            if self._started:
                return False
            raise ConsentRequiredError(
                replace(
                    self.decision,
                    primary=choice,
                    classification=context_classification(self.decision.classification, messages),
                )
            )
        return True

    def validate(self, messages: list[ChatMessage]) -> None:
        """Check the initial actual destination before persisting a retryable turn."""
        if not self._check_consent(self._choices(messages)[0], messages):
            raise PolicyError("Additional consent is required; this turn cannot be replayed safely")

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        from jarvis_core.router.router import RouterError

        r = self.router
        errors = []
        async with asyncio.timeout(90):
            for i, choice in enumerate(self._choices(messages)):
                if not self._check_consent(choice, messages):
                    continue
                outbound = messages
                reverse: dict[str, str] = {}
                if choice.requires_redaction:
                    outbound, reverse = r._redactor.redact_messages(messages)
                await r._emit(
                    "attempt",
                    provider=choice.provider_name,
                    requires_redaction=choice.requires_redaction,
                )
                try:
                    self._started = True
                    provider = r._get_provider(choice.provider_name)
                    async with asyncio.timeout(45):
                        response = await provider.chat(
                            outbound,
                            model=model if i == 0 else choice.model,
                            max_tokens=max_tokens,
                            temperature=temperature,
                            tools=tools,
                        )
                except (LLMProviderError, TimeoutError, KeyError) as exc:
                    errors.append(type(exc).__name__)
                    await r._emit("failed", provider=choice.provider_name, error=type(exc).__name__)
                    continue
                response = r._redactor.reverse_response(response, reverse)
                await r.emit_succeeded(response, self.decision)
                return response
        await r._emit("exhausted", attempts=[c.provider_name for c in self._choices(messages)])
        raise RouterError(f"all providers failed: {', '.join(errors)}")

    async def chat_stream(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        usage_sink: list[Usage] | None = None,
    ) -> AsyncGenerator[str, None]:
        from jarvis_core.router.router import RouterError

        choices = self._choices(messages)
        async with asyncio.timeout(90):
            for i, choice in enumerate(choices):
                if not self._check_consent(choice, messages):
                    continue
                emitted = False
                attempt_usage: list[Usage] = []
                outbound = messages
                reverse: dict[str, str] = {}
                if choice.requires_redaction:
                    outbound, reverse = self.router._redactor.redact_messages(messages)
                restorer = PlaceholderRestorer(self.router._redactor, reverse)
                await self.router._emit(
                    "attempt",
                    provider=choice.provider_name,
                    requires_redaction=choice.requires_redaction,
                )
                try:
                    self._started = True
                    provider = self.router._get_provider(choice.provider_name)
                    async with asyncio.timeout(45):
                        async for raw in provider.chat_stream(
                            outbound,
                            model=model if i == 0 else choice.model,
                            max_tokens=max_tokens,
                            temperature=temperature,
                            usage_sink=attempt_usage,
                        ):
                            chunk = restorer.feed(raw)
                            if chunk:
                                emitted = True
                                yield chunk
                        tail = restorer.flush()
                        if tail:
                            emitted = True
                            yield tail
                    if usage_sink is not None:
                        usage_sink.extend(attempt_usage)
                    await self.router._emit("succeeded", provider=choice.provider_name)
                    return
                except (LLMProviderError, TimeoutError, KeyError) as exc:
                    await self.router._emit(
                        "failed", provider=choice.provider_name, error=type(exc).__name__
                    )
                    if emitted:
                        raise
        raise RouterError("All permitted streaming providers failed")

    async def health(self) -> ProviderHealth:
        return await self.router._get_provider(self.name).health()

    async def aclose(self) -> None:
        pass
