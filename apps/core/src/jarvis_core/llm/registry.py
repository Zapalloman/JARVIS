"""Provider registry.

Single source of truth for which providers exist, what their config is, and
how to instantiate them. The router (Phase 1.4) asks the registry for a
provider by name; nothing else should construct providers directly.

The YAML schema is intentionally tiny:

    providers:
      ollama-local:
        kind: ollama
        base_url: http://localhost:11434
        default_model: qwen2.5:3b
      nim-cloud:
        kind: openai_compatible
        base_url: https://integrate.api.nvidia.com/v1
        api_key_env: NVIDIA_NIM_API_KEY
        default_model: deepseek-ai/deepseek-v4-pro
        extra_body:
          chat_template_kwargs:
            thinking: false
    default: ollama-local

Validation lives in Pydantic so a malformed YAML fails loudly at startup
rather than at first call.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator

from jarvis_core.llm.base import LLMProvider, LLMProviderError
from jarvis_core.llm.ollama_provider import OllamaProvider
from jarvis_core.llm.openai_compatible_provider import OpenAICompatibleProvider


class OllamaSpec(BaseModel):
    kind: Literal["ollama"]
    base_url: str
    default_model: str


class OpenAICompatibleSpec(BaseModel):
    kind: Literal["openai_compatible"]
    base_url: str
    api_key_env: str = Field(
        description="Name of the env var holding the api key (NOT the key itself)."
    )
    default_model: str
    extra_body: dict[str, Any] | None = None


ProviderSpec = OllamaSpec | OpenAICompatibleSpec


class RegistryFile(BaseModel):
    """Top-level YAML document."""

    providers: dict[str, ProviderSpec]
    default: str

    @model_validator(mode="after")
    def _default_must_exist(self) -> RegistryFile:
        if self.default not in self.providers:
            raise ValueError(
                f"`default: {self.default!r}` not found in providers "
                f"(known: {sorted(self.providers)})"
            )
        return self


class ProviderRegistry:
    """In-memory registry of instantiated providers.

    Lazy: providers are built on first `get()` call so that an unused
    cloud provider with a missing env var doesn't blow up startup.
    """

    def __init__(self, file: RegistryFile, *, env: dict[str, str] | None = None) -> None:
        self._file = file
        self._env = env if env is not None else dict(os.environ)
        self._cache: dict[str, LLMProvider] = {}

    @property
    def default_name(self) -> str:
        return self._file.default

    def names(self) -> list[str]:
        return list(self._file.providers)

    def spec(self, name: str) -> ProviderSpec:
        try:
            return self._file.providers[name]
        except KeyError as e:
            raise LLMProviderError(f"unknown provider {name!r}") from e

    def get(self, name: str | None = None) -> LLMProvider:
        chosen = name or self._file.default
        if chosen in self._cache:
            return self._cache[chosen]
        spec = self.spec(chosen)
        provider = self._build(chosen, spec)
        self._cache[chosen] = provider
        return provider

    def _build(self, name: str, spec: ProviderSpec) -> LLMProvider:
        if isinstance(spec, OllamaSpec):
            return OllamaProvider(
                name=name,
                base_url=spec.base_url,
                default_model=spec.default_model,
            )
        # OpenAICompatibleSpec
        api_key = self._env.get(spec.api_key_env, "")
        return OpenAICompatibleProvider(
            name=name,
            base_url=spec.base_url,
            api_key=api_key,
            default_model=spec.default_model,
            extra_body=spec.extra_body,
        )

    async def aclose(self) -> None:
        for p in self._cache.values():
            await p.aclose()
        self._cache.clear()


def load_registry(path: Path, *, env: dict[str, str] | None = None) -> ProviderRegistry:
    """Parse a YAML file into a registry. Raises LLMProviderError on bad input."""
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise LLMProviderError(f"providers config not found: {path}") from e
    except yaml.YAMLError as e:
        raise LLMProviderError(f"invalid YAML in {path}: {e}") from e
    if not isinstance(raw, dict):
        raise LLMProviderError(f"{path}: expected a mapping at the top level")
    try:
        file = RegistryFile.model_validate(raw)
    except ValidationError as e:
        raise LLMProviderError(f"{path}: {e}") from e
    return ProviderRegistry(file, env=env)
