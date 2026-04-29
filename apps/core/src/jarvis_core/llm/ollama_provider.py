"""Local Ollama adapter.

Talks to a running `ollama serve` over its native HTTP API (not the OpenAI
compatibility shim — fewer moving parts, and the native shape gives us the
`done`/`total_duration` metadata directly).

Reference: https://github.com/ollama/ollama/blob/main/docs/api.md
"""

from __future__ import annotations

from typing import Any

import httpx

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
    Usage,
)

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
        # `tools` accepted for forward compat; Ollama supports tool-calling on
        # some models but we don't wire it until Phase 1.5.
        del tools
        chosen_model = model or self.default_model
        options: dict[str, Any] = {}
        if max_tokens is not None:
            # Ollama uses `num_predict`, not `max_tokens`.
            options["num_predict"] = max_tokens
        if temperature is not None:
            options["temperature"] = temperature

        payload: dict[str, Any] = {
            "model": chosen_model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
        }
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
            raise LLMProviderError(f"ollama returned no string content: {data!r}")

        finish_reason = data.get("done_reason") or ("stop" if data.get("done") else None)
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
