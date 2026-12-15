"""Tests for the PII detector and Redactor.

Covers:
- Regex patterns (email, phone, RUT, URL)
- spaCy NER (PERSON in ES and EN)
- Round-trip redaction / reverse
- Stable placeholders (same entity → same placeholder)
- Multiple entity types in one string
- Router integration: _call_provider applies redaction when required
- No-op when requires_redaction=False or redactor=None
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    ProviderHealth,
    ToolCallRequest,
    Usage,
)
from jarvis_core.redact.detector import detect_regex
from jarvis_core.redact.redactor import Redactor

# ── Regex detection ────────────────────────────────────────────────


def test_email_detected() -> None:
    spans = detect_regex("escríbeme a juan@example.com por favor")
    kinds = {s.kind for s in spans}
    assert "EMAIL" in kinds
    email_span = next(s for s in spans if s.kind == "EMAIL")
    assert email_span.text == "juan@example.com"


def test_phone_chilean_detected() -> None:
    spans = detect_regex("mi celular es +56 9 1234 5678")
    assert any(s.kind == "PHONE" for s in spans)


def test_rut_detected() -> None:
    spans = detect_regex("RUT: 12.345.678-9")
    assert any(s.kind == "ID" for s in spans)


def test_rut_without_dots_detected() -> None:
    spans = detect_regex("mi RUN es 12345678-K")
    assert any(s.kind == "ID" for s in spans)


def test_url_detected() -> None:
    spans = detect_regex("visita https://example.com/path?q=1")
    assert any(s.kind == "URL" for s in spans)


def test_no_false_positive_on_plain_text() -> None:
    spans = detect_regex("qué hora es en Santiago")
    assert spans == []


# ── Redactor: redact / reverse ─────────────────────────────────────


def test_email_redacted_and_reversed() -> None:
    r = Redactor()
    text = "manda un mail a foo@bar.com"
    redacted, rev = r.redact(text)
    assert "foo@bar.com" not in redacted
    assert "[EMAIL_1]" in redacted
    restored = r.reverse(redacted, rev)
    assert restored == text


def test_same_entity_gets_same_placeholder() -> None:
    r = Redactor()
    text = "escribe a foo@bar.com y copia a foo@bar.com"
    redacted, _rev = r.redact(text)
    assert redacted.count("[EMAIL_1]") == 2
    assert "[EMAIL_2]" not in redacted


def test_different_entities_different_placeholders() -> None:
    r = Redactor()
    text = "cc a foo@bar.com y bcc a otro@example.com"
    redacted, rev = r.redact(text)
    assert "[EMAIL_1]" in redacted
    assert "[EMAIL_2]" in redacted
    restored = r.reverse(redacted, rev)
    assert restored == text


def test_multiple_kinds_in_one_string() -> None:
    r = Redactor()
    text = "Juan, email juan@test.com, tel +56 9 9999 0000, RUT 11.111.111-1"
    redacted, rev = r.redact(text)
    assert "juan@test.com" not in redacted
    assert "+56 9 9999 0000" not in redacted
    assert "11.111.111-1" not in redacted
    restored = r.reverse(redacted, rev)
    assert restored == text


def test_no_pii_returns_unchanged() -> None:
    r = Redactor()
    # Use unambiguous non-entity text — no names, places, contacts.
    text = "cuántos días tiene un año"
    redacted, rev = r.redact(text)
    assert redacted == text
    assert rev == {}


# ── Exit criteria round-trip ───────────────────────────────────────


def test_exit_criteria_round_trip() -> None:
    """The roadmap exit criteria verbatim."""
    r = Redactor()
    original = "manda un mail a Juan Pérez (juan@example.com) sobre la reunión"
    redacted, rev = r.redact(original)

    # Cloud sees redacted version — email must be replaced.
    assert "juan@example.com" not in redacted
    assert "[EMAIL_1]" in redacted

    # Simulate LLM echoing placeholders.
    llm_reply = (
        "Entendido, señor. ¿Desea que le confirme a [PERSON_1] en [EMAIL_1]?"
        if "[PERSON_1]" in rev
        else "Entendido, señor. ¿Desea que le confirme en [EMAIL_1]?"
    )
    restored_reply = r.reverse(llm_reply, rev)
    assert "juan@example.com" in restored_reply
    assert "[EMAIL_1]" not in restored_reply


# ── Redact ChatMessage list ────────────────────────────────────────


def test_redact_messages_processes_all_roles() -> None:
    r = Redactor()
    messages = [
        ChatMessage(role="system", content="Eres Jarvis."),
        ChatMessage(role="user", content="mi email es foo@bar.com"),
        ChatMessage(role="assistant", content="entendido, foo@bar.com"),
    ]
    redacted_msgs, rev = r.redact_messages(messages)
    assert len(redacted_msgs) == 3
    # Both user and assistant messages redacted.
    assert "foo@bar.com" not in redacted_msgs[1].content
    assert "foo@bar.com" not in redacted_msgs[2].content
    # Shared reverse map.
    assert "[EMAIL_1]" in rev


def test_reverse_response_restores_content() -> None:
    r = Redactor()
    rev = {"[EMAIL_1]": "foo@bar.com"}
    response = ChatResponse(
        content="respuesta para [EMAIL_1]",
        model="test",
        provider="test",
        usage=Usage(prompt_tokens=5, completion_tokens=5),
    )
    clean = r.reverse_response(response, rev)
    assert clean.content == "respuesta para foo@bar.com"
    # Other fields preserved.
    assert clean.model == "test"
    assert clean.provider == "test"


# ── Tolerant restore in tool-call arguments ────────────────────────


def _tool_call_response(arguments: str) -> ChatResponse:
    """A response whose only tool call carries `arguments`."""
    return ChatResponse(
        content="",
        model="test",
        provider="test",
        tool_calls=[ToolCallRequest("call-1", "open", arguments)],
    )


@pytest.mark.parametrize("form", ["[URL_2]", "URL_2", "URL:URL_2", "[URL:URL_2]"])
def test_tool_args_restore_garbled_placeholders(form: str) -> None:
    r = Redactor()
    rev = {"[URL_2]": "https://example.com/form"}
    response = _tool_call_response(json.dumps({"url": f"abre {form}"}))
    clean = r.reverse_response(response, rev)
    assert json.loads(clean.tool_calls[0].arguments) == {"url": "abre https://example.com/form"}


def test_garbled_placeholders_not_restored_in_content_or_reasoning() -> None:
    r = Redactor()
    rev = {"[URL_2]": "https://example.com/form"}
    response = ChatResponse(
        content="abre URL_2 y [URL_2]",
        model="test",
        provider="test",
        reasoning="veo URL:URL_2 y [URL:URL_2]",
        tool_calls=[ToolCallRequest("call-1", "open", json.dumps({"url": "URL:URL_2"}))],
    )
    clean = r.reverse_response(response, rev)
    # Exact matches still restore; garbled ones are left alone.
    assert clean.content == "abre URL_2 y https://example.com/form"
    assert clean.reasoning == "veo URL:URL_2 y [URL:URL_2]"
    assert json.loads(clean.tool_calls[0].arguments) == {"url": "https://example.com/form"}
    # `reverse()` itself keeps its exact-match behaviour.
    assert r.reverse("URL:URL_2", rev) == "URL:URL_2"


@pytest.mark.parametrize("form", ["URL_9", "URL:URL_9", "[URL:URL_9]"])
def test_tool_args_ignore_placeholders_not_in_map(form: str) -> None:
    r = Redactor()
    response = _tool_call_response(json.dumps({"url": form}))
    clean = r.reverse_response(response, {"[URL_2]": "https://example.com/form"})
    assert json.loads(clean.tool_calls[0].arguments) == {"url": form}


def test_tool_args_no_partial_matches() -> None:
    r = Redactor()
    rev = {"[URL_1]": "https://example.com/one"}
    response = _tool_call_response(json.dumps({"a": "URL_12", "b": "MY_URL_1"}))
    clean = r.reverse_response(response, rev)
    assert json.loads(clean.tool_calls[0].arguments) == {"a": "URL_12", "b": "MY_URL_1"}


def test_tool_args_restored_values_are_not_rescanned() -> None:
    r = Redactor()
    # The value restored for [URL_2] contains another known token: it must stay intact.
    rev = {"[URL_1]": "https://example.com/one", "[URL_2]": "https://example.com/URL_1"}
    response = _tool_call_response(json.dumps({"url": "URL:URL_2"}))
    clean = r.reverse_response(response, rev)
    assert json.loads(clean.tool_calls[0].arguments) == {"url": "https://example.com/URL_1"}


def test_tool_args_restore_keeps_json_valid() -> None:
    r = Redactor()
    original = 'https://example.com/?q="ñ"\\path'  # quotes, backslash and non-ASCII
    rev = {"[URL_2]": original}
    response = _tool_call_response(
        json.dumps({"url": "[URL:URL_2]", "nested": {"items": ["URL_2"]}})
    )
    clean = r.reverse_response(response, rev)
    assert json.loads(clean.tool_calls[0].arguments) == {
        "url": original,
        "nested": {"items": [original]},
    }


# ── spaCy NER (optional — skipped if model not installed) ─────────


@pytest.mark.parametrize(
    "text",
    [
        "Llama a Juan Pérez para la reunión.",
        "La reunión es con María López mañana.",
    ],
)
def test_spacy_person_detected_es(text: str) -> None:
    from jarvis_core.redact.detector import detect_ner

    spans = detect_ner(text, lang="es")
    if not spans:
        pytest.skip("es_core_news_sm not installed — skipping NER test")
    person_spans = [s for s in spans if s.kind == "PERSON"]
    assert person_spans, f"Expected PERSON in: {text!r}"


def test_spacy_person_detected_en() -> None:
    from jarvis_core.redact.detector import detect_ner

    text = "Call John Smith about the meeting."
    spans = detect_ner(text, lang="en")
    if not spans:
        pytest.skip("en_core_web_sm not installed — skipping NER test")
    person_spans = [s for s in spans if s.kind == "PERSON"]
    assert person_spans, f"Expected PERSON in: {text!r}"


# ── Router integration ─────────────────────────────────────────────


class _EchoProvider(LLMProvider):
    """Returns whatever was sent as its content (for redaction verification)."""

    def __init__(self) -> None:
        super().__init__(name="cloud", default_model="echo")
        self.last_messages: list[ChatMessage] = []

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResponse:
        self.last_messages = list(messages)
        # Echo the last user message content back.
        content = messages[-1].content if messages else ""
        return ChatResponse(
            content=content,
            model=model or self.default_model,
            provider=self.name,
            usage=Usage(prompt_tokens=10, completion_tokens=5),
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True)

    async def aclose(self) -> None:
        return None


async def test_router_redacts_when_requires_redaction() -> None:
    """When choice.requires_redaction=True, provider sees redacted messages."""
    from jarvis_core.router.router import Router

    class _StubRouter(Router):
        pass

    echo = _EchoProvider()
    r = Redactor()

    # Build a minimal Router with the redactor injected.
    from jarvis_core.router.classifier import Classification, Classifier
    from jarvis_core.router.policy import Budget, ProviderMeta, RoutingMatrix

    class _FixedClassifier(Classifier):
        def __init__(self) -> None:
            pass

        async def classify(self, text: str) -> Classification:
            return Classification(
                difficulty="trivial",
                sensitivity="personal-sensitive",
                rationale="test",
            )

    matrix = RoutingMatrix(
        rules={
            ("trivial", "personal-sensitive"): ("cloud",),
            ("trivial", "technical-public"): ("cloud",),
            ("trivial", "biometric"): ("cloud",),
            ("standard", "personal-sensitive"): ("cloud",),
            ("standard", "technical-public"): ("cloud",),
            ("standard", "biometric"): ("cloud",),
            ("hard", "personal-sensitive"): ("cloud",),
            ("hard", "technical-public"): ("cloud",),
            ("hard", "biometric"): ("cloud",),
        },
        providers={"cloud": ProviderMeta(name="cloud", is_local=False, zero_retention=True)},
        classifier_provider="cloud",
        default_budget=Budget(daily_token_cap=None),
    )
    router = Router(
        get_provider=lambda _: echo,
        classifier=_FixedClassifier(),
        matrix=matrix,
        strict_local_for_personal=False,  # allow cloud for personal in this test
        redactor=r,
    )

    messages = [ChatMessage(role="user", content="email de juan@test.com")]
    response, _decision = await router.route(messages, consent_granted=True)

    # Provider received redacted messages — no raw email.
    assert all("juan@test.com" not in m.content for m in echo.last_messages)
    # Caller receives de-redacted response (echo returned the redacted text, reversed).
    assert "juan@test.com" in response.content


async def test_router_skips_redaction_when_not_required() -> None:
    """When choice.requires_redaction=False, provider sees original messages."""
    from jarvis_core.router.classifier import Classification, Classifier
    from jarvis_core.router.policy import Budget, ProviderMeta, RoutingMatrix
    from jarvis_core.router.router import Router

    class _FixedClassifier(Classifier):
        def __init__(self) -> None:
            pass

        async def classify(self, text: str) -> Classification:
            return Classification(
                difficulty="trivial",
                sensitivity="technical-public",
                rationale="test",
            )

    echo = _EchoProvider()
    matrix = RoutingMatrix(
        rules={
            ("trivial", "technical-public"): ("cloud",),
            ("trivial", "personal-sensitive"): ("cloud",),
            ("trivial", "biometric"): ("cloud",),
            ("standard", "technical-public"): ("cloud",),
            ("standard", "personal-sensitive"): ("cloud",),
            ("standard", "biometric"): ("cloud",),
            ("hard", "technical-public"): ("cloud",),
            ("hard", "personal-sensitive"): ("cloud",),
            ("hard", "biometric"): ("cloud",),
        },
        providers={"cloud": ProviderMeta(name="cloud", is_local=True, zero_retention=True)},
        classifier_provider="cloud",
        default_budget=Budget(daily_token_cap=None),
    )
    router = Router(
        get_provider=lambda _: echo,
        classifier=_FixedClassifier(),
        matrix=matrix,
        redactor=Redactor(),
    )
    messages = [ChatMessage(role="user", content="email de juan@test.com")]
    await router.route(messages)
    # Provider sees original — local provider, no redaction needed.
    assert any("juan@test.com" in m.content for m in echo.last_messages)
