"""LLM provider abstraction.

Phase 1.3 ships the contract (`LLMProvider`) and two adapters: a local Ollama
provider and an OpenAI-compatible one (good for NIM, OpenRouter, DeepSeek,
etc.). The router (Phase 1.4) consumes this layer.
"""

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
    Usage,
)
from jarvis_core.llm.ollama_provider import OllamaProvider
from jarvis_core.llm.openai_compatible_provider import OpenAICompatibleProvider
from jarvis_core.llm.registry import (
    ProviderRegistry,
    ProviderSpec,
    RegistryFile,
    load_registry,
)

__all__ = [
    "ChatMessage",
    "ChatResponse",
    "LLMProvider",
    "LLMProviderError",
    "OllamaProvider",
    "OpenAICompatibleProvider",
    "ProviderHealth",
    "ProviderRegistry",
    "ProviderSpec",
    "RegistryFile",
    "Usage",
    "load_registry",
]
