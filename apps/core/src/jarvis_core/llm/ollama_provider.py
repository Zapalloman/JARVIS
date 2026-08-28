"""Local Ollama adapter.

Talks to a running `ollama serve` over its native HTTP API (not the OpenAI
compatibility shim — fewer moving parts, and the native shape gives us the
`done`/`total_duration` metadata directly).

Reference: https://github.com/ollama/ollama/blob/main/docs/api.md
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
    ToolCallRequest,
    Usage,
)

_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL | re.IGNORECASE)
_THINK_OPEN_RE = re.compile(r"<think>.*", re.DOTALL | re.IGNORECASE)


def _strip_thinking(text: str) -> str:
    if "<think>" not in text.lower():
        return text
    cleaned = _THINK_RE.sub("", text)
    if "<think>" in cleaned.lower():
        cleaned = _THINK_OPEN_RE.sub("", cleaned)
    return cleaned.lstrip()

_DEFAULT_TIMEOUT = httpx.Timeout(60.0, connect=5.0)


class OllamaProvider(LLMProvider):
    """Async wrapper around the Ollama HTTP API."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        default_model: str,
        timeout: httpx.Timeout | float | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(name=name, default_model=default_model)
        self._base_url = base_url.rstrip("/")
        # Allow injection for tests; otherwise build a managed client.
        self._client = client or httpx.AsyncClient(
            base_url=self._base_url,
            timeout=timeout or _DEFAULT_TIMEOUT,
        )
        self._owns_client = client is None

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
        options: dict[str, Any] = {}
        if max_tokens is not None:
            # Ollama uses `num_predict`, not `max_tokens`.
            options["num_predict"] = max_tokens
        if temperature is not None:
            options["temperature"] = temperature

        payload: dict[str, Any] = {
            "model": chosen_model,
            "messages": [_serialize_ollama_message(m) for m in messages],
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        if options:
            payload["options"] = options

        try:
            resp = await self._client.post("/api/chat", json=payload)
            resp.raise_for_status()
        except httpx.HTTPError as e:
            raise LLMProviderError(f"ollama chat failed: {e}") from e

        data = resp.json()
        msg = data.get("message") or {}
        content = msg.get("content")
        if not isinstance(content, str):
            # Ollama may return content=None when only tool_calls present
            content = content or ""
            if not isinstance(content, str):
                raise LLMProviderError(f"ollama returned no string content: {data!r}")
        content = _strip_thinking(content)

        # Parse tool_calls when present (Ollama native format)
        raw_tool_calls = msg.get("tool_calls") or []
        tool_calls: list[ToolCallRequest] = []
        for idx, tc in enumerate(raw_tool_calls):
            fn = tc.get("function") or {}
            name = fn.get("name") or ""
            args = fn.get("arguments") or {}
            # Ollama may return arguments as dict or string
            args_str = json.dumps(args, ensure_ascii=False) if isinstance(args, dict) else str(args)
            tool_calls.append(
                ToolCallRequest(
                    id=tc.get("id") or f"call_{idx}",
                    name=name,
                    arguments=args_str,
                )
            )

        finish_reason = data.get("done_reason") or ("stop" if data.get("done") else None)
        # Ollama signals tool_calls via done_reason or just presence of tool_calls
        if tool_calls and finish_reason in (None, "stop"):
            finish_reason = "tool_calls"
        usage = Usage(
            prompt_tokens=data.get("prompt_eval_count"),
            completion_tokens=data.get("eval_count"),
            total_tokens=(
                (data.get("prompt_eval_count") or 0) + (data.get("eval_count") or 0)
                if data.get("prompt_eval_count") is not None or data.get("eval_count") is not None
                else None
            ),
        )
        return ChatResponse(
            content=content,
            model=str(data.get("model", chosen_model)),
            provider=self.name,
            finish_reason=finish_reason,
            usage=usage,
            reasoning=None,  # native API doesn't separate reasoning today
            raw=data,
            tool_calls=tool_calls,
        )

    async def health(self) -> ProviderHealth:
        try:
            resp = await self._client.get("/api/tags")
            resp.raise_for_status()
        except httpx.HTTPError as e:
            return ProviderHealth(ok=False, detail=f"unreachable: {e}")
        return ProviderHealth(ok=True, detail=None)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()


def _serialize_ollama_message(msg: ChatMessage) -> dict[str, Any]:
    """Convert ChatMessage to Ollama wire format, including tool support."""
    if msg.role == "tool":
        # Ollama expects tool results as role "tool" with content
        return {"role": "tool", "content": msg.content, "tool_call_id": msg.tool_call_id or ""}
    if msg.tool_calls:
        parsed_calls = []
        for tc in msg.tool_calls:
            try:
                stripped = tc.arguments.strip()
                args_val = json.loads(tc.arguments) if stripped.startswith("{") else tc.arguments
            except json.JSONDecodeError:
                args_val = tc.arguments
            parsed_calls.append({"function": {"name": tc.name, "arguments": args_val}})
        return {
            "role": msg.role,
            "content": msg.content or "",
            "tool_calls": parsed_calls,
        }
    return {"role": msg.role, "content": msg.content}
