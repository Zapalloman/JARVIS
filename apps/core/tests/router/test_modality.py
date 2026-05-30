"""Execution-modality selector (Phase 3g)."""

from __future__ import annotations

from jarvis_core.router.classifier import Classification
from jarvis_core.router.modality import select_modality


def _cls(*, realtime: bool = False, action: bool = False) -> Classification:
    return Classification(
        difficulty="standard",
        sensitivity="personal-sensitive",
        rationale="test",
        needs_realtime=realtime,
        needs_action_tool=action,
    )


def test_pure_chat_has_no_modality() -> None:
    assert select_modality("hola, cómo estás", _cls(), has_api_tool=False) is None


def test_realtime_lookup_is_web() -> None:
    d = select_modality("precio del bitcoin", _cls(realtime=True), has_api_tool=False)
    assert d is not None
    assert d.modality == "web"
    assert d.downgraded_from is None


def test_action_with_api_tool_is_fast_api() -> None:
    d = select_modality("agéndame un evento el viernes", _cls(action=True), has_api_tool=True)
    assert d is not None
    assert d.modality == "fast_api"


def test_action_without_api_tool_falls_back_to_web() -> None:
    d = select_modality("haz la cosa", _cls(action=True), has_api_tool=False)
    assert d is not None
    assert d.modality == "web"


def test_explicit_browser_cue_when_available() -> None:
    d = select_modality(
        "entra a mi correo y envía un mensaje a Z",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=True,
    )
    assert d is not None
    assert d.modality == "supervised_browser"
    assert d.downgraded_from is None


def test_browser_cue_downgrades_to_fast_api_when_unavailable() -> None:
    d = select_modality(
        "entra a mi correo y envía un mensaje a Z",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=False,
    )
    assert d is not None
    assert d.modality == "fast_api"
    assert d.downgraded_from == "supervised_browser"


def test_browser_cue_downgrades_to_web_without_api_tool() -> None:
    d = select_modality(
        "muéstrame en pantalla cómo lo haces",
        _cls(),
        has_api_tool=False,
        supervised_available=False,
    )
    assert d is not None
    assert d.modality == "web"
    assert d.downgraded_from == "supervised_browser"


def test_cue_match_is_accent_and_case_insensitive() -> None:
    # The cue list stores "muestrame en pantalla" (no accent); the input has it.
    d = select_modality(
        "MUÉSTRAME EN PANTALLA el resultado",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=True,
    )
    assert d is not None
    assert d.modality == "supervised_browser"


def test_explicit_cue_beats_realtime() -> None:
    d = select_modality(
        "búscame el clima en el navegador",
        _cls(realtime=True),
        has_api_tool=False,
        supervised_available=True,
    )
    assert d is not None
    assert d.modality == "supervised_browser"


def test_extra_browser_cues_are_merged() -> None:
    d = select_modality(
        " enséñame el proceso ",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=True,
        extra_browser_cues=["enséñame"],
    )
    assert d is not None
    assert d.modality == "supervised_browser"
