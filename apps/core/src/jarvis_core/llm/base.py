"""LLM provider contract.

The router (Phase 1.4) talks to providers through this interface only. Each
adapter (Ollama, OpenAI-compatible, …) hides its transport quirks behind it.

We intentionally keep the surface narrow: non-streaming `chat()` plus a
`health()` probe. Streaming and tool-calling will extend the contract when a
later phase actually needs them — adding them prematurely locks us in to
shapes that may not survive contact with the real router.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]


class LLMProviderError(RuntimeError):
    """Raised when a provider fails in a way callers can react to (HTTP error,
    bad response shape, missing credentials, etc.). Bugs still surface as
    their original exception types."""


@dataclass(frozen=True)
class ToolCallRequest:
    """A single tool call requested by the LLM (OpenAI tool_calls format).

    `arguments` is a JSON string as the provider sends it — callers must
    `json.loads(arguments)` before passing to the dispatcher.
    """

    id: str
    name: str
    arguments: str


@dataclass(frozen=True)
class ChatMessage:
    """One message in a chat exchange. Mirrors the OpenAI shape closely.

    For a normal turn: set `role` and `content`.
    For an assistant tool-call request: set `role="assistant"`, `content=""`
      (or any preamble), and `tool_calls`.
    For a tool result: set `role="tool"`, `content=<result>`, `tool_call_id`.

    `reasoning_content` carries the model's thinking trace for providers that
    expose it (Kimi K2.6 extended thinking, DeepSeek-R1, etc.). When present
    on an assistant tool-call message, it MUST be echoed back in the next
    request or the provider rejects the conversation with a 400 error.
    """

    role: Role
    content: str = ""
    tool_calls: list[ToolCallRequest] | None = None
    tool_call_id: str | None = None
    reasoning_content: str | None = None
    # Internal routing metadata; adapters must not serialize it to the wire.
    sensitivity: Literal["technical-public", "personal-sensitive", "biometric"] = "technical-public"
    # Opaque transport correlation; never part of message content or the JSON body.
    conversation_id: str | None = None


@dataclass(frozen=True)
class Usage:
    """Token accounting reported by the provider, when available."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class ChatResponse:
    """A single non-streaming completion.

    `reasoning` carries the model's thinking trace when the provider exposes
    it (e.g. NIM with `chat_template_kwargs.thinking=True`, DeepSeek-R1's
    `reasoning_content`). `None` when not present — callers should not depend
    on it.

    `tool_calls` is populated when the LLM wants to invoke tools
    (`finish_reason == "tool_calls"`). Empty list means a plain text response.
    """

    content: str
    model: str
    provider: str
    finish_reason: str | None = None
    usage: Usage = field(default_factory=Usage)
    reasoning: str | None = None
    raw: dict[str, Any] | None = None
    tool_calls: list[ToolCallRequest] = field(default_factory=list)


@dataclass(frozen=True)
class ProviderHealth:
    """Result of a lightweight liveness probe."""

    ok: bool
    detail: str | None = None


class LLMProvider(ABC):
    """Abstract LLM provider. Subclasses implement transport + parsing."""

    name: str
    default_model: str

    def __init__(self, *, name: str, default_model: str) -> None:
        self.name = name
        self.default_model = default_model

    @abstractmethod
    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        """Send `messages` and return a single completion.

        `tools` is accepted for forward compatibility but providers may ignore
        it until Phase 1.5 (tool execution). `model` falls back to
        `self.default_model` when not given.
        """

    async def chat_stream(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        usage_sink: list[Usage] | None = None,
    ) -> AsyncGenerator[str, None]:
        """Streaming version of chat(). Yields text chunks as they arrive.

        Default implementation calls chat() and yields the full response as a
        single chunk. Providers that support native streaming should override.

        `usage_sink`, if given, receives one `Usage` object after the stream
        ends — populated by providers that report token counts.
        """
        response = await self.chat(
            messages,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        if usage_sink is not None:
            usage_sink.append(response.usage)
        yield response.content

    @abstractmethod
    async def health(self) -> ProviderHealth:
        """Liveness probe. Cheap, side-effect-free, no tokens charged."""

    @abstractmethod
    async def aclose(self) -> None:
        """Release HTTP clients / sockets. Idempotent."""
