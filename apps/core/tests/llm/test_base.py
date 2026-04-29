"""Sanity for the base dataclasses + ABC."""

from __future__ import annotations

import dataclasses

import pytest

from jarvis_core.llm.base import ChatMessage, ChatResponse, LLMProvider, Usage


def test_chat_message_is_frozen() -> None:
    m = ChatMessage(role="user", content="hola")
    with pytest.raises(dataclasses.FrozenInstanceError):
        m.content = "bye"  # type: ignore[misc]


def test_chat_response_defaults() -> None:
    r = ChatResponse(content="hi", model="m", provider="p")
    assert r.finish_reason is None
    assert r.usage == Usage()
    assert r.reasoning is None
    assert r.raw is None


def test_llm_provider_is_abstract() -> None:
    with pytest.raises(TypeError):
        LLMProvider(name="x", default_model="y")  # type: ignore[abstract]
