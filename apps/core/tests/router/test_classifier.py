"""Classifier parsing + provider interaction."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
)
from jarvis_core.router.classifier import (
    Classification,
    Classifier,
    RuleBasedClassifier,
)


class _StubProvider(LLMProvider):
    """Captures the last `chat()` call and returns a canned response."""

    def __init__(self, content: str = "{}") -> None:
        super().__init__(name="stub", default_model="stub-model")
        self.last_messages: list[ChatMessage] | None = None
        self.last_kwargs: dict[str, Any] = {}
        self._content = content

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
        self.last_kwargs = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "tools": tools,
        }
        return ChatResponse(
            content=self._content,
            model=model or self.default_model,
            provider=self.name,
        )

    async def health(self) -> ProviderHealth:
        return ProviderHealth(ok=True)

    async def aclose(self) -> None:
        return None


async def test_parses_well_formed_json() -> None:
    provider = _StubProvider(
        content='{"difficulty": "trivial", "sensitivity": "technical-public", '
        '"rationale": "saluda"}'
    )
    classifier = Classifier(provider, model="qwen2.5:3b")
    result = await classifier.classify("hola")
    assert result == Classification(
        difficulty="trivial",
        sensitivity="technical-public",
        rationale="saluda",
    )
    assert provider.last_kwargs["model"] == "qwen2.5:3b"
    assert provider.last_kwargs["temperature"] == 0.0
    assert provider.last_messages is not None
    # System prompt + user text
    assert provider.last_messages[0].role == "system"
    assert provider.last_messages[1].role == "user"
    assert provider.last_messages[1].content == "hola"


async def test_extracts_json_block_from_messy_output() -> None:
    """Small models often wrap JSON in fences or add a stray prose sentence."""
    provider = _StubProvider(
        content=(
            "Sure, here is the classification:\n"
            "```json\n"
            '{"difficulty": "hard", "sensitivity": "technical-public", '
            '"rationale": "diseño de algoritmo"}\n'
            "```"
        )
    )
    result = await Classifier(provider).classify("diseña un planner")
    assert result.difficulty == "hard"
    assert result.sensitivity == "technical-public"


async def test_no_json_falls_back_safe() -> None:
    provider = _StubProvider(content="I cannot classify this.")
    result = await Classifier(provider).classify("???")
    assert result.difficulty == "hard"
    assert result.sensitivity == "personal-sensitive"
    assert "no JSON block" in result.rationale


async def test_invalid_json_falls_back_safe() -> None:
    provider = _StubProvider(content="{not valid json}")
    result = await Classifier(provider).classify("???")
    assert result.difficulty == "hard"
    assert result.sensitivity == "personal-sensitive"


async def test_invalid_difficulty_falls_back() -> None:
    provider = _StubProvider(
        content='{"difficulty": "easy", "sensitivity": "technical-public", "rationale": "x"}'
    )
    result = await Classifier(provider).classify("hi")
    assert result.difficulty == "hard"
    assert result.sensitivity == "technical-public"
    assert "invalid difficulty" in result.rationale


async def test_invalid_sensitivity_falls_back() -> None:
    provider = _StubProvider(
        content='{"difficulty": "trivial", "sensitivity": "secret", "rationale": "x"}'
    )
    result = await Classifier(provider).classify("hi")
    assert result.difficulty == "trivial"
    assert result.sensitivity == "personal-sensitive"
    assert "invalid sensitivity" in result.rationale


async def test_non_object_json_falls_back() -> None:
    provider = _StubProvider(content="[1, 2, 3]")
    result = await Classifier(provider).classify("hi")
    assert result.difficulty == "hard"
    assert result.sensitivity == "personal-sensitive"


async def test_provider_errors_propagate() -> None:
    provider = _StubProvider()
    provider.chat = AsyncMock(side_effect=LLMProviderError("boom"))  # type: ignore[method-assign]
    with pytest.raises(LLMProviderError, match="boom"):
        await Classifier(provider).classify("hi")


# ── RuleBasedClassifier ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "phrase",
    [
        "léeme mi correo",
        "qué hay en mi calendario hoy",
        "cuál era mi contraseña de github",
        "mi cuenta del banco",
        "mi reunión de las 3",
        "agéndalo en mi agenda",
        "muéstrame mis contactos",
        "check my email",
        "what's on my calendar",
        "my password is leaking",
    ],
)
async def test_rule_classifier_personal_phrases(phrase: str) -> None:
    result = await RuleBasedClassifier().classify(phrase)
    assert result.sensitivity == "personal-sensitive"


@pytest.mark.parametrize(
    "phrase",
    [
        # Workspace-local destinations: not personal-sensitive on their own.
        "guarda esto en mis notas",
        "abre mis archivos del proyecto",
        "lee mis documentos del repo",
        "save this to my notes",
        "open my file readme.md",
        "scan my document folder",
    ],
)
async def test_rule_classifier_workspace_phrases_are_not_personal(
    phrase: str,
) -> None:
    result = await RuleBasedClassifier().classify(phrase)
    assert result.sensitivity != "personal-sensitive"


# ── needs_realtime detection ────────────────────────────────────────────


@pytest.mark.parametrize(
    "phrase",
    [
        # Search verbs — explicit lookup intent
        "busca el precio del bitcoin",
        "buscar vuelos a Madrid",
        "encuentra restaurantes cerca",
        "search for the current BTC price",
        "find the latest SpaceX news",
        "fetch the weather in Santiago",
        # Temporal markers — "now/today/latest"
        "dime cuál es el Wordle de hoy",
        "¿cuál es el Wordle de hoy?",
        "qué pasó ahora con el dólar",
        "noticias actuales sobre Apple",
        "la última versión de Python",
        "what is happening now in Ukraine",
        "today's stock movement",
        # Realtime content nouns
        "¿cuál es el clima de Santiago?",
        "cotización del dólar",
        "dame el pronóstico del tiempo",
        "las noticias sobre SpaceX",
        "what's the weather in London?",
        "stock price of NVDA",
        # Combined signals
        "latest news about OpenAI",
        "weather forecast for tomorrow",
    ],
)
async def test_rule_classifier_detects_realtime_phrases(phrase: str) -> None:
    result = await RuleBasedClassifier().classify(phrase)
    assert result.needs_realtime is True, f"expected needs_realtime=True for {phrase!r}"


@pytest.mark.parametrize(
    "phrase",
    [
        # Pure chat
        "hola",
        "cómo estás",
        "gracias",
        "ok",
        "perfecto",
        # Chitchat carrying a temporal word must NOT trigger realtime — routing
        # "¿cómo estás hoy?" to the opencode CLI cost ~20s for "bien" (2026-06-17).
        "¿cómo estás hoy?",
        "cómo estás hoy",
        "hola, cómo te va hoy",
        "how are you doing today",
        # Static knowledge — LLM can answer from training
        "qué opinas de la IA?",
        "explícame qué es un algoritmo",
        "cuál es la capital de Chile?",
        "cómo funciona la fotosíntesis",
        "qué es la termodinámica",
        # Action-only verbs — these need local tools (file_write, app_launch)
        # via Scout, NOT opencode realtime. Should classify as needs_realtime=False.
        "guarda esto en mis notas",
        "ejecuta el script de backup",
        "abre el archivo config.yaml",
        "descarga el reporte mensual",
        "schedule a meeting for tomorrow",
        "send an email to Javier",
        # Historical — clearly not realtime
        "quién ganó la segunda guerra mundial",
        "en qué año cayó el muro de Berlín",
    ],
)
async def test_rule_classifier_static_no_realtime(phrase: str) -> None:
    result = await RuleBasedClassifier().classify(phrase)
    assert result.needs_realtime is False, f"expected needs_realtime=False for {phrase!r}"


@pytest.mark.parametrize(
    "phrase",
    [
        # Conjugations / clitics the exact-verb match used to miss
        "envíame un correo de prueba a mí mismo",
        "quiero que envíes un correo de prueba",
        "escríbeme un correo de prueba",
        "envia un correo de prueba",  # no accent
        "agéndame dentista mañana a las 3",
        # Productivity nouns alone are enough (any verb form)
        "agrega un evento al calendario el lunes",
        "lee el último correo",
        "revisa mi bandeja de entrada",
        # Short browser follow-ups (KI-28): multi-word pronoun forms stay
        # actionable; single-word ones ("ábrelo") are chat_only by design and
        # route via the browser cue instead (see test_modality).
        "muéstramelo en pantalla",
        "ábreme ese correo",
    ],
)
async def test_rule_classifier_productivity_intent_routes_to_tools(phrase: str) -> None:
    result = await RuleBasedClassifier().classify(phrase)
    assert result.needs_action_tool is True, f"expected needs_action_tool=True for {phrase!r}"


async def test_rule_classifier_mail_search_is_local_not_realtime() -> None:
    # "busca mis correos" must reach the local gmail tools, never opencode realtime.
    result = await RuleBasedClassifier().classify("busca mis correos del banco")
    assert result.needs_action_tool is True
    assert result.needs_realtime is False


@pytest.mark.parametrize(
    "phrase",
    [
        "tengo mucha envidia de mi vecino",  # 'envidia' must not match the 'envi' family
        "qué opinas de la vida",
        "hola cómo estás",
    ],
)
async def test_rule_classifier_no_false_action_positives(phrase: str) -> None:
    result = await RuleBasedClassifier().classify(phrase)
    assert result.needs_action_tool is False, f"unexpected needs_action_tool=True for {phrase!r}"


async def test_llm_classifier_parses_needs_realtime_true() -> None:
    provider = _StubProvider(
        content='{"difficulty": "standard", "sensitivity": "technical-public", '
        '"rationale": "busca precio", "needs_realtime": true}'
    )
    result = await Classifier(provider).classify("busca el precio del bitcoin")
    assert result.needs_realtime is True


async def test_llm_classifier_parses_needs_realtime_false() -> None:
    provider = _StubProvider(
        content='{"difficulty": "trivial", "sensitivity": "technical-public", '
        '"rationale": "saludo", "needs_realtime": false}'
    )
    result = await Classifier(provider).classify("hola")
    assert result.needs_realtime is False


async def test_llm_classifier_missing_needs_realtime_defaults_false() -> None:
    provider = _StubProvider(
        content='{"difficulty": "trivial", "sensitivity": "technical-public", "rationale": "x"}'
    )
    result = await Classifier(provider).classify("hola")
    assert result.needs_realtime is False


async def test_llm_classifier_accepts_legacy_needs_tools_key() -> None:
    """Backward-compat: older classifier prompts still emit needs_tools."""
    provider = _StubProvider(
        content='{"difficulty": "standard", "sensitivity": "technical-public", '
        '"rationale": "legacy", "needs_tools": true}'
    )
    result = await Classifier(provider).classify("busca el precio del bitcoin")
    assert result.needs_realtime is True


# ── needs_action_tool detection ─────────────────────────────────────────


@pytest.mark.parametrize(
    "phrase",
    [
        # Spanish — local action verbs
        "guarda esto en mis notas",
        "escribe un email para Javier",
        "ejecuta el script de backup",
        "abre el archivo config.yaml",
        "envía un mensaje a mi hermano",
        "agenda una reunión para mañana",
        "recuérdame comprar leche",
        "descarga el reporte mensual",
        # English
        "save this to my notes",
        "write a file with this content",
        "schedule a meeting for tomorrow",
        "send an email to Javier",
        "launch firefox",
    ],
)
async def test_rule_classifier_detects_action_phrases(phrase: str) -> None:
    result = await RuleBasedClassifier().classify(phrase)
    assert result.needs_action_tool is True, f"expected needs_action_tool=True for {phrase!r}"


@pytest.mark.parametrize(
    "phrase",
    [
        # Pure chat — no action verb
        "hola",
        "cómo estás",
        "qué opinas de la IA",
        "explícame qué es un algoritmo",
        # Realtime queries but no action — opencode handles them, not local tools
        "¿cuál es el precio del Bitcoin?",
        "qué temperatura hace en Santiago",
        "noticias de hoy",
    ],
)
async def test_rule_classifier_no_action_for_chat_or_realtime(phrase: str) -> None:
    result = await RuleBasedClassifier().classify(phrase)
    assert result.needs_action_tool is False, f"expected needs_action_tool=False for {phrase!r}"


async def test_llm_classifier_parses_needs_action_tool() -> None:
    provider = _StubProvider(
        content='{"difficulty": "standard", "sensitivity": "technical-public", '
        '"rationale": "save action", "needs_action_tool": true}'
    )
    result = await Classifier(provider).classify("guarda esto")
    assert result.needs_action_tool is True


async def test_llm_classifier_missing_needs_action_tool_defaults_false() -> None:
    provider = _StubProvider(
        content='{"difficulty": "trivial", "sensitivity": "technical-public", "rationale": "x"}'
    )
    result = await Classifier(provider).classify("hola")
    assert result.needs_action_tool is False
