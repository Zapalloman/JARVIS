"""Tests for `jarvis_core.persona`."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import BaseModel

from jarvis_core.persona import (
    CORE_PERSONA,
    MOOD_DIRECTIVE,
    OPERATING_PRINCIPLES,
    SAFETY_FRAME,
    SUPERVISED_BROWSER_DIRECTIVE,
    PersonaContext,
    assemble_system_prompt,
)
from jarvis_core.tools.base import Tool, ToolContext


class _Args(BaseModel):
    pass


class _FakeTool(Tool[_Args, str]):
    name = "noop"
    description = "Does nothing — for tests."
    args_schema = _Args
    sensitivity = "safe"

    async def execute(self, args: _Args, ctx: ToolContext) -> str:
        return "ok"


def test_assemble_includes_all_static_layers() -> None:
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))
    prompt = assemble_system_prompt(ctx)
    assert CORE_PERSONA in prompt
    assert OPERATING_PRINCIPLES in prompt
    assert SAFETY_FRAME in prompt


def test_safety_frame_is_last() -> None:
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))
    prompt = assemble_system_prompt(ctx)
    assert prompt.rfind(SAFETY_FRAME) > prompt.rfind(OPERATING_PRINCIPLES)
    assert prompt.endswith(SAFETY_FRAME)


def test_includes_utc_time() -> None:
    when = datetime(2026, 5, 7, 12, 30, tzinfo=UTC)
    ctx = PersonaContext(now_utc=when)
    prompt = assemble_system_prompt(ctx)
    assert "2026-05-07T12:30:00+00:00" in prompt


def test_supervised_browser_directive_added_when_hinted() -> None:
    ctx = PersonaContext(
        now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC),
        tools=(_FakeTool(),),
        modality_hint="supervised_browser",
    )
    prompt = assemble_system_prompt(ctx)
    assert SUPERVISED_BROWSER_DIRECTIVE in prompt
    # The directive must sit before the safety frame (which is always last).
    assert prompt.rfind(SUPERVISED_BROWSER_DIRECTIVE) < prompt.rfind(SAFETY_FRAME)


def test_supervised_browser_directive_absent_by_default() -> None:
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC), tools=(_FakeTool(),))
    prompt = assemble_system_prompt(ctx)
    assert SUPERVISED_BROWSER_DIRECTIVE not in prompt


def test_supervised_browser_directive_enforces_brief_spoken_reply() -> None:
    """KI-35: in browser mode the spoken reply must be one sentence, not the page dump."""
    # The owner is watching the screen, so the directive forbids reciting the
    # email body / inbox and asks for a one-sentence confirmation instead.
    assert "BREVÍSIMA" in SUPERVISED_BROWSER_DIRECTIVE
    assert "NUNCA vuelques el cuerpo del correo" in SUPERVISED_BROWSER_DIRECTIVE


def test_owner_email_injected_when_present() -> None:
    when = datetime(2026, 5, 7, 12, 0, tzinfo=UTC)
    ctx = PersonaContext(now_utc=when, owner_email="me@example.com")
    prompt = assemble_system_prompt(ctx)
    assert "Correo del señor: me@example.com" in prompt
    assert "placeholder" in prompt


def test_owner_email_absent_by_default() -> None:
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))
    assert "Correo del señor" not in assemble_system_prompt(ctx)


def test_includes_local_time_when_zone_provided() -> None:
    when = datetime(2026, 5, 7, 12, 0, tzinfo=UTC)
    ctx = PersonaContext(now_utc=when, timezone="America/Santiago")
    prompt = assemble_system_prompt(ctx)
    assert "America/Santiago" in prompt
    # Santiago is UTC-4 in May (no DST in winter switch yet) — human format
    assert "Hora actual del señor: 08:00" in prompt or "Hora actual del señor: 09:00" in prompt
    # Human date in BOTH languages — a Spanish-only date drags an English
    # turn into Spanish (KI-39): the model quotes it verbatim.
    assert "mayo" in prompt
    assert "May" in prompt
    assert "jueves" in prompt
    assert "Thursday" in prompt
    # UTC remains as technical reference
    assert "Referencia técnica (UTC):" in prompt


def test_language_rule_anchors_to_last_message() -> None:
    """The hard language rule (KI-39, chat path): the LAST user message sets
    the reply language, immune to conversation momentum."""
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))
    prompt = assemble_system_prompt(ctx)
    assert "REGLA DE IDIOMA" in prompt
    assert "ÚLTIMO mensaje" in prompt


def test_unknown_zone_is_non_fatal() -> None:
    ctx = PersonaContext(
        now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC),
        timezone="Not/A_Real_Zone",
    )
    prompt = assemble_system_prompt(ctx)
    assert "inválida" in prompt
    assert CORE_PERSONA in prompt


def test_lists_tools_when_present() -> None:
    tool: Tool[Any, Any] = _FakeTool()
    ctx = PersonaContext(
        now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC),
        tools=[tool],
    )
    prompt = assemble_system_prompt(ctx)
    assert "noop" in prompt
    assert "Does nothing" in prompt
    # Sensitivity is intentionally NOT shown to the LLM — the dispatcher handles
    # confirmation, and showing it caused the LLM to ask verbally for permission.
    assert "safe" not in prompt


def test_no_tools_renders_explicit_none() -> None:
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))
    prompt = assemble_system_prompt(ctx)
    assert "ninguna en este turno" in prompt


def test_no_tools_uses_chat_only_guidance() -> None:
    """When no tools are advertised, the prompt must include the explicit
    "do NOT emit text function calls" rule instead of TOOL_USE_GUIDANCE.

    Regression for 2026-05-23: Scout emitted `<function=web_search(...)>>`
    in plain text on pure-chat turns because the system prompt still
    invited tool use.
    """
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))
    prompt = assemble_system_prompt(ctx)
    assert "PROHIBIDO" in prompt
    assert "<function=" in prompt  # the forbidden pattern is named explicitly
    # Tool-mode guidance must be absent.
    assert "function-calling" not in prompt


def test_with_tools_uses_tool_use_guidance() -> None:
    tool: Tool[Any, Any] = _FakeTool()
    ctx = PersonaContext(
        now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC),
        tools=[tool],
    )
    prompt = assemble_system_prompt(ctx)
    assert "function-calling" in prompt
    # Chat-only marker must be absent in tool mode.
    assert "PROHIBIDO" not in prompt


def test_anti_fabrication_rule_in_every_prompt() -> None:
    """The model must never fabricate the contents of a file/email/document it
    hasn't actually read — applies to BOTH tool and chat-only turns.

    Regression for KI-20/KI-21 (2026-05-26): a bare "sí" confirmation routed to
    the tool-less chat path, and Scout invented a CV summary ("empresa XXX")
    from the filename in context instead of saying it hadn't read the file.
    """
    tool: Tool[Any, Any] = _FakeTool()
    for ctx in (
        PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC)),  # chat-only
        PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC), tools=[tool]),
    ):
        prompt = assemble_system_prompt(ctx)
        assert "NUNCA inventes el contenido" in prompt


def test_chat_only_forbids_inventing_file_content() -> None:
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))  # no tools
    prompt = assemble_system_prompt(ctx)
    assert "NO inventes su contenido" in prompt


def test_recent_turns_count_is_surfaced() -> None:
    ctx = PersonaContext(
        now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC),
        recent_turns=[("user", "hola"), ("assistant", "buenas, señor")],
    )
    prompt = assemble_system_prompt(ctx)
    assert "Turnos previos cargados en contexto: 2" in prompt


def test_no_recent_turns_renders_session_nueva() -> None:
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))
    prompt = assemble_system_prompt(ctx)
    assert "sesión nueva" in prompt


@pytest.mark.parametrize(
    "field",
    ["mayordomo", "señor", "untrusted", "honesto"],
)
def test_prompt_contains_key_phrases(field: str) -> None:
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))
    assert field in assemble_system_prompt(ctx)


def test_persona_tolerates_mispronounced_name() -> None:
    """STT (Whisper small/cpu) often mishears "Jarvis" as Yarvis/Yarbis/etc.
    The persona must instruct the model to NOT correct those mispronunciations
    so the conversation flows naturally."""
    ctx = PersonaContext(now_utc=datetime(2026, 5, 7, 12, 0, tzinfo=UTC))
    prompt = assemble_system_prompt(ctx)
    # Common STT variants observed in /tmp/jarvis-tui.log on 2026-05-23
    for variant in ["Yarvis", "Yarbis", "Jervis"]:
        assert variant in prompt, f"expected persona to whitelist STT variant {variant!r}"
    # And an explicit "don't correct" instruction.
    assert "NUNCA corrijas" in prompt


def test_reply_language_directive_added_when_pinned() -> None:
    from jarvis_core.persona import REPLY_LANGUAGE_DIRECTIVES

    for lang in ("es", "en"):
        ctx = PersonaContext(
            now_utc=datetime(2026, 7, 5, 12, 0, tzinfo=UTC),
            reply_language=lang,
        )
        prompt = assemble_system_prompt(ctx)
        assert REPLY_LANGUAGE_DIRECTIVES[lang] in prompt
        assert prompt.rfind(REPLY_LANGUAGE_DIRECTIVES[lang]) < prompt.rfind(SAFETY_FRAME)


def test_reply_language_directive_absent_by_default_and_for_unknown() -> None:
    from jarvis_core.persona import REPLY_LANGUAGE_DIRECTIVES

    for reply_language in (None, "fr"):
        ctx = PersonaContext(
            now_utc=datetime(2026, 7, 5, 12, 0, tzinfo=UTC),
            reply_language=reply_language,
        )
        prompt = assemble_system_prompt(ctx)
        for directive in REPLY_LANGUAGE_DIRECTIVES.values():
            assert directive not in prompt


def test_mood_directive_present_by_default_before_safety_frame() -> None:
    prompt = assemble_system_prompt(PersonaContext(now_utc=datetime.now(UTC)))
    assert MOOD_DIRECTIVE in prompt
    assert prompt.index(MOOD_DIRECTIVE) < prompt.index(SAFETY_FRAME)


def test_mood_directive_can_be_turned_off() -> None:
    prompt = assemble_system_prompt(PersonaContext(now_utc=datetime.now(UTC), mood_tags=False))
    assert MOOD_DIRECTIVE not in prompt
    assert "[[mood" not in prompt
