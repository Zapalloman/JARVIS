"""Registry: YAML → typed provider instances; lazy build; default resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from jarvis_core.llm.base import LLMProviderError
from jarvis_core.llm.ollama_provider import OllamaProvider
from jarvis_core.llm.openai_compatible_provider import OpenAICompatibleProvider
from jarvis_core.llm.registry import load_registry

YAML_OK = """\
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
"""


def _write(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "providers.yaml"
    p.write_text(body, encoding="utf-8")
    return p


async def test_loads_and_builds_default(tmp_path: Path) -> None:
    reg = load_registry(_write(tmp_path, YAML_OK), env={"NVIDIA_NIM_API_KEY": "k"})
    assert reg.default_name == "ollama-local"
    assert sorted(reg.names()) == ["nim-cloud", "ollama-local"]
    p = reg.get()
    assert isinstance(p, OllamaProvider)
    assert p.default_model == "qwen2.5:3b"
    # Same instance is cached.
    assert reg.get() is p
    await reg.aclose()


async def test_builds_openai_compatible_with_env(tmp_path: Path) -> None:
    reg = load_registry(_write(tmp_path, YAML_OK), env={"NVIDIA_NIM_API_KEY": "secret"})
    p = reg.get("nim-cloud")
    assert isinstance(p, OpenAICompatibleProvider)
    assert p.default_model == "deepseek-ai/deepseek-v4-pro"
    await reg.aclose()


async def test_missing_env_var_raises_on_build(tmp_path: Path) -> None:
    reg = load_registry(_write(tmp_path, YAML_OK), env={})
    # Default is ollama-local, so building it doesn't need the key.
    reg.get("ollama-local")
    # Building nim-cloud should now fail because the env var is empty.
    with pytest.raises(LLMProviderError, match="no api_key"):
        reg.get("nim-cloud")
    await reg.aclose()


def test_unknown_provider_name(tmp_path: Path) -> None:
    reg = load_registry(_write(tmp_path, YAML_OK), env={"NVIDIA_NIM_API_KEY": "k"})
    with pytest.raises(LLMProviderError, match="unknown provider"):
        reg.get("does-not-exist")


def test_default_must_reference_known_provider(tmp_path: Path) -> None:
    bad = """\
providers:
  ollama-local:
    kind: ollama
    base_url: http://localhost:11434
    default_model: qwen2.5:3b
default: nope
"""
    with pytest.raises(LLMProviderError):
        load_registry(_write(tmp_path, bad))


def test_unknown_kind_rejected(tmp_path: Path) -> None:
    bad = """\
providers:
  weird:
    kind: martian
    base_url: x
    default_model: y
default: weird
"""
    with pytest.raises(LLMProviderError):
        load_registry(_write(tmp_path, bad))


def test_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(LLMProviderError, match="not found"):
        load_registry(tmp_path / "nope.yaml")
