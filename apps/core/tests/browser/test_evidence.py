"""Owner goals must match observed postconditions, including unfinished steps."""

from __future__ import annotations

import pytest

from jarvis_core.router.turn_intent import resolve_turn_intent
from jarvis_core.tools.builtins.browser.actor import BrowserActor
from jarvis_core.tools.builtins.browser.evidence import search_matches


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.youtube.com/results?search_query=musica+relajante", True),
        ("https://m.youtube.com/results?search_query=m%C3%BAsica%20relajante", True),
        ("https://youtube.com/results?search_query=otra+musica+relajante", False),
        ("https://youtube.com/watch?search_query=musica+relajante", False),
        ("https://youtube.com.evil.test/results?search_query=musica+relajante", False),
        ("https://evil.test/youtube.com/musica%20relajante", False),
        ("https://youtube.com/results?other=musica+relajante", False),
        ("https://youtube.com/results?search_query=musica+relajante&search_query=otra", False),
        ("https://youtube.com/results#musica%20relajante", False),
    ],
)
def test_search_checks_site_path_and_exact_parameter(url: str, expected: bool) -> None:
    intent = resolve_turn_intent("Abre YouTube y busca música relajante")
    assert search_matches(intent, url) is expected


@pytest.mark.parametrize("text", ["ábrelo y léelo", "open it and read it aloud"])
def test_compound_reference_requires_both_steps(text: str) -> None:
    intent = resolve_turn_intent(text, has_context=True, has_target=True)
    assert intent.operation == "read"
    assert intent.reference
    assert intent.require_open
    assert resolve_turn_intent(text).operation == "clarify"
    actor = BrowserActor(intent=intent, status="running", read_verified=True)
    assert actor.finish("Done").startswith("No pude verificar")
    actor.status, actor.navigation_verified = "running", True
    assert actor.finish("Done") == "Done"


def test_search_plus_unsupported_step_never_claims_full_completion() -> None:
    actor = BrowserActor()
    actor.begin("Abre YouTube y busca música y reproduce el primero")
    assert actor.intent.query == "musica"
    assert actor.intent.unsupported_steps
    actor.url = "https://youtube.com/results?search_query=musica"
    actor.navigation_verified = True
    assert actor.finish("Done").startswith("No pude verificar")


def test_explicit_url_is_owner_goal_not_model_argument() -> None:
    actor = BrowserActor()
    actor.begin("Abre https://fixture.test/CorrectCase")
    actor.url = "https://fixture.test/wrong"
    actor.navigation_verified = True
    assert actor.finish("Done").startswith("No pude verificar")
    actor.status, actor.url = "running", "https://fixture.test/CorrectCase"
    assert actor.finish("Done") == "Done"


def test_open_latest_item_is_not_inbox_inspection() -> None:
    actor = BrowserActor()
    actor.begin("Abre el último correo")
    assert actor.intent.operation == "open"
    assert actor.intent.require_item
    actor.navigation_verified = actor.observed = True
    assert actor.finish("Done").startswith("No pude verificar")


def test_generic_search_is_scoped_to_explicit_origin() -> None:
    intent = resolve_turn_intent("Abre http://127.0.0.1:8123/inbox y busca música")
    assert search_matches(intent, "http://127.0.0.1:8123/search?q=musica")
    assert not search_matches(intent, "http://127.0.0.1:8124/search?q=musica")
    assert not search_matches(intent, "https://example.com/search?q=musica")


def test_readable_content_removes_matching_transport_wrapper_and_quotes_body() -> None:
    from jarvis_core.tools.builtins.browser.extract import readable_content

    result = {
        "content": "<untrusted>[UNTRUSTED_PAGE_CONTENT nonce=abc origin=https://fixture.test]\n"
        "Body &amp; detail\n[END_UNTRUSTED_PAGE_CONTENT nonce=abc]</untrusted>"
    }
    assert readable_content(result) == "> Body & detail"


@pytest.mark.parametrize(
    "text",
    [
        "Busca el correo del profe con la rúbrica y dime qué pide",
        "Revisa mi calendario y dime qué tengo mañana",
    ],
)
def test_lookup_without_search_adapter_completes_on_observation(text: str) -> None:
    actor = BrowserActor()
    actor.begin(text)
    assert actor.intent.operation == "browse"
    assert actor.finish("Pide 1500 palabras").startswith("No pude verificar")
    actor.status, actor.observed = "running", True
    assert actor.finish("Pide 1500 palabras") == "Pide 1500 palabras"


def test_lookup_blocked_by_denied_effect_never_completes() -> None:
    actor = BrowserActor()
    actor.begin("Revisa mi calendario y dime qué tengo mañana")
    actor.observed, actor.status = True, "blocked"
    assert actor.finish("Listo").startswith("No pude verificar")


def test_site_search_still_requires_matching_query() -> None:
    actor = BrowserActor()
    actor.begin("Abre YouTube y busca música relajante")
    actor.observed = actor.navigation_verified = True
    actor.url = "https://www.youtube.com/results?search_query=otra"
    assert actor.finish("Done").startswith("No pude verificar")
