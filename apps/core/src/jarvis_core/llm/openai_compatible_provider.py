"""OpenAI-compatible adapter.

Works against any backend that implements the OpenAI chat-completions API:
NVIDIA NIM (`https://integrate.api.nvidia.com/v1`), OpenRouter, DeepSeek, the
real OpenAI, etc. Differences live entirely in the YAML config (base_url,
api key env var, default model, optional `extra_body`).

`extra_body` is passed through verbatim. NIM uses it for things like
`{"chat_template_kwargs": {"thinking": True, "reasoning_effort": "max"}}`.

When the upstream model emits a separate reasoning trace (NIM's
`reasoning_content`, DeepSeek-R1, …) we surface it on `ChatResponse.reasoning`
without polluting `content`.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import urlparse

from openai import APIError, AsyncOpenAI

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
    ToolCallRequest,
    Usage,
)

# Thinking models (minimax-m3, kimi, deepseek, qwen3) emit <think>...</think>
# in the content field when the provider does not separate reasoning_content.
# The orchestrator's persona is breve por defecto, so this internal trace
# must never reach the user. Stripped once per response at the provider seam
# so every client (CLI/TUI/PWA/voice) benefits.
_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
_THINK_OPEN_RE = re.compile(r"<think>.*", re.DOTALL | re.IGNORECASE)


def _strip_thinking(text: str) -> str:
    """Remove <think> blocks from model output, handling truncated streams."""
    if "<think>" not in text.lower():
        return text
    cleaned = _THINK_RE.sub("", text)
    # If the model was cut mid-think (no closing tag), drop the dangling open.
    if "<think>" in cleaned.lower():
        cleaned = _THINK_OPEN_RE.sub("", cleaned)
    return cleaned.lstrip()


class OpenAICompatibleProvider(LLMProvider):
    """Async OpenAI-compatible chat provider."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        default_model: str,
        extra_body: dict[str, Any] | None = None,
        client: AsyncOpenAI | None = None,
    ) -> None:
        super().__init__(name=name, default_model=default_model)
        if not api_key:
            raise LLMProviderError(
                f"provider {name!r} has no api_key — check the env var named in providers.yaml"
            )
        self._base_url = base_url
        self._extra_body = dict(extra_body or {})
        self._client = client or AsyncOpenAI(base_url=base_url, api_key=api_key)
        self._owns_client = client is None

    def _conversation_headers(self, messages: list[ChatMessage]) -> dict[str, str]:
        if urlparse(self._base_url).hostname != "opencode.ai":
            return {}
        sid = next((m.conversation_id for m in reversed(messages) if m.conversation_id), None)
        # Anonymous one-shot calls get their own ID. Never mutate shared client
        # headers: concurrent conversations and retries must not contaminate each other.
        opaque = hashlib.sha256((sid or uuid.uuid4().hex).encode()).hexdigest()
        return {"User-Agent": "jarvis/0.1", "x-opencode-session": "jarvis-" + opaque}

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        chosen_model = model or self.default_model

        kwargs: dict[str, Any] = {
            "model": chosen_model,
            "messages": [_serialize_message(m) for m in messages],
            "stream": False,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if self._extra_body:
            kwargs["extra_body"] = self._extra_body
        if headers := self._conversation_headers(messages):
            kwargs["extra_headers"] = headers

        try:
            completion = await self._client.chat.completions.create(**kwargs)
        except APIError as e:
            raise LLMProviderError(f"{self.name} chat failed: {e}") from e

        if not completion.choices:
            raise LLMProviderError(f"{self.name} returned no choices: {completion!r}")
        choice = completion.choices[0]
        msg = choice.message
        content = _strip_thinking(msg.content or "")
        # Some providers expose reasoning via `reasoning_content` (DeepSeek-R1
        # style) or `reasoning` (NIM). model_extra captures non-OpenAI fields.
        extra = getattr(msg, "model_extra", None) or {}
        reasoning = extra.get("reasoning_content") or extra.get("reasoning")
        # If reasoning was delivered inline as <think>, surface it there.
        if reasoning is None and msg.content and "<think>" in msg.content.lower():
            m = re.search(r"<think>(.*?)</think>", msg.content, re.DOTALL | re.IGNORECASE)
            if m:
                reasoning = m.group(1).strip() or None

        # Parse tool_calls from the assistant message when present.
        raw_tool_calls = getattr(msg, "tool_calls", None) or []
        tool_calls = [
            ToolCallRequest(
                id=tc.id,
                name=tc.function.name,
                arguments=tc.function.arguments,
            )
            for tc in raw_tool_calls
        ]

        usage_obj = completion.usage
        usage = Usage(
            prompt_tokens=getattr(usage_obj, "prompt_tokens", None),
            completion_tokens=getattr(usage_obj, "completion_tokens", None),
            total_tokens=getattr(usage_obj, "total_tokens", None),
        )
        return ChatResponse(
            content=content,
            model=str(getattr(completion, "model", chosen_model)),
            provider=self.name,
            finish_reason=choice.finish_reason,
            usage=usage,
            reasoning=reasoning,
            raw=completion.model_dump() if hasattr(completion, "model_dump") else None,
            tool_calls=tool_calls,
        )

    async def chat_stream(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        usage_sink: list[Usage] | None = None,
    ) -> AsyncGenerator[str, None]:
        """Stream text chunks via the OpenAI-compatible streaming API.

        Requests usage data from the provider (stream_options) so that the
        final chunk carries token counts. When `usage_sink` is given, appends
        one `Usage` object after all text chunks are exhausted.
        """
        chosen_model = model or self.default_model
        kwargs: dict[str, Any] = {
            "model": chosen_model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature
        if self._extra_body:
            kwargs["extra_body"] = self._extra_body
        if headers := self._conversation_headers(messages):
            kwargs["extra_headers"] = headers

        try:
            stream = await self._client.chat.completions.create(**kwargs)
            raw_acc = ""
            prev_clean_len = 0
            async for chunk in stream:
                if chunk.choices:
                    delta = chunk.choices[0].delta.content
                    if delta:
                        raw_acc += delta
                        cleaned = _strip_thinking(raw_acc)
                        if len(cleaned) > prev_clean_len:
                            yield cleaned[prev_clean_len:]
                            prev_clean_len = len(cleaned)
                elif chunk.usage is not None and usage_sink is not None:
                    u = chunk.usage
                    usage_sink.append(
                        Usage(
                            prompt_tokens=getattr(u, "prompt_tokens", None),
                            completion_tokens=getattr(u, "completion_tokens", None),
                            total_tokens=getattr(u, "total_tokens", None),
                        )
                    )
        except APIError as e:
            raise LLMProviderError(f"{self.name} stream failed: {e}") from e

    async def health(self) -> ProviderHealth:
        # `models.list` is the canonical OpenAI-compatible liveness probe; it
        # exercises auth + connectivity without burning chat tokens.
        try:
            await self._client.models.list()
        except APIError as e:
            return ProviderHealth(ok=False, detail=f"models.list failed: {e}")
        except Exception as e:
            return ProviderHealth(ok=False, detail=f"transport error: {e}")
        return ProviderHealth(ok=True, detail=None)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.close()


def _serialize_message(msg: ChatMessage) -> dict[str, Any]:
    """Convert a ChatMessage to the dict the OpenAI wire format expects.

    Handles three cases:
    - Normal user/system/assistant messages: {role, content}.
    - Assistant tool-call request: {role, content, tool_calls: [...]}.
    - Tool result: {role, tool_call_id, content}.
    """
    if msg.role == "tool":
        return {"role": "tool", "tool_call_id": msg.tool_call_id or "", "content": msg.content}
    if msg.tool_calls:
        d: dict[str, Any] = {
            "role": msg.role,
            "content": msg.content or None,
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": tc.arguments},
                }
                for tc in msg.tool_calls
            ],
        }
        # Providers with extended thinking (Kimi K2.6, DeepSeek-R1) require
        # reasoning_content to be echoed back in assistant tool-call messages.
        if msg.reasoning_content is not None:
            d["reasoning_content"] = msg.reasoning_content
        return d
    return {"role": msg.role, "content": msg.content}
