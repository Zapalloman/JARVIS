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


def test_browser_follow_up_cues_route_to_supervised() -> None:
    """Short pronoun follow-ups ("ábrelo", "muéstramelo", "léemelo") must route
    to supervised_browser when the session is live (KI-28)."""
    phrases = ["ábrelo", "ábrela", "muéstramelo en pantalla", "léemelo", "pásamelo", "ábreme ese"]
    for phrase in phrases:
        d = select_modality(
            phrase,
            _cls(),
            has_api_tool=True,
            supervised_available=True,
            active_supervised_session=True,
        )
        assert d is not None, phrase
        assert d.modality == "supervised_browser", phrase


def test_browser_follow_up_downgrades_when_supervised_unavailable() -> None:
    """Same phrase with the browser actor unavailable downgrades to fast_api."""
    d = select_modality(
        "ábrelo",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=False,
        active_supervised_session=False,
    )
    assert d is not None
    assert d.modality == "fast_api"
    assert d.downgraded_from == "supervised_browser"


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


# ── Sticky modality (KI-27): stay in the open supervised browser ──────────


def test_active_session_makes_cueless_action_sticky() -> None:
    # Follow-up turn omits the cue but a supervised browser is already open →
    # stay supervised instead of dropping back to the API.
    d = select_modality(
        "abre el último mensaje",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=True,
        active_supervised_session=True,
    )
    assert d is not None
    assert d.modality == "supervised_browser"
    assert "sticky" in d.reason


def test_active_session_keeps_realtime_lookup_in_browser() -> None:
    d = select_modality(
        "busca el precio del dólar",
        _cls(realtime=True),
        has_api_tool=False,
        supervised_available=True,
        active_supervised_session=True,
    )
    assert d is not None
    assert d.modality == "supervised_browser"


def test_active_session_does_not_trap_pure_chat() -> None:
    # An open browser must NOT force unrelated chit-chat into the browser.
    d = select_modality(
        "qué hora es",
        _cls(),
        has_api_tool=False,
        supervised_available=True,
        active_supervised_session=True,
    )
    assert d is None


def test_sticky_without_active_session_falls_back_to_api() -> None:
    # Same cue-less action, but no open session → normal fast_api path.
    d = select_modality(
        "abre el último mensaje",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=True,
        active_supervised_session=False,
    )
    assert d is not None
    assert d.modality == "fast_api"


def test_sticky_downgrades_when_supervised_unavailable() -> None:
    # Active session but the capability flag is off → downgrade like a cue would.
    d = select_modality(
        "abre el último mensaje",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=False,
        active_supervised_session=True,
    )
    assert d is not None
    assert d.modality == "fast_api"
    assert d.downgraded_from == "supervised_browser"


def test_semantic_browser_intent_enters_browser() -> None:
    # KI-28: no literal cue, but the embedding detector flagged browser intent.
    d = select_modality(
        "léeme el correo",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=True,
        semantic_browser_intent=True,
    )
    assert d is not None
    assert d.modality == "supervised_browser"
    assert d.reason == "semantic browser intent"


def test_semantic_browser_intent_downgrades_when_unavailable() -> None:
    d = select_modality(
        "léeme el correo",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=False,
        semantic_browser_intent=True,
    )
    assert d is not None
    assert d.modality == "fast_api"
    assert d.downgraded_from == "supervised_browser"


def test_no_semantic_intent_keeps_fast_api() -> None:
    # Detector said "not browser" → behave exactly as before (no regression).
    d = select_modality(
        "agéndame un evento el viernes",
        _cls(action=True),
        has_api_tool=True,
        supervised_available=True,
        semantic_browser_intent=False,
    )
    assert d is not None
    assert d.modality == "fast_api"
