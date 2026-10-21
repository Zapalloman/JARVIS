"""Synthetic multi-turn BrowserOS contract; no owner account or external effect."""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import BaseModel

from jarvis_core.router.turn_intent import resolve_turn_intent
from jarvis_core.tools.base import (
    ConfirmationProvider,
    Tool,
    ToolConsentDeniedError,
    ToolContext,
    ToolError,
)
from jarvis_core.tools.builtins.browser import (
    BrowserClickTool,
    BrowserExtractTool,
    BrowserFillTool,
    BrowserOpenTool,
    BrowserSelectTool,
    BrowserSnapshotTool,
)
from jarvis_core.tools.builtins.browser import actor as actors
from jarvis_core.tools.builtins.browser import session as transport
from jarvis_core.tools.dispatcher import ToolDispatcher
from jarvis_core.tools.session_consent import SessionConsentCache

INBOX = (
    '- link "Project Aurora update" [ref=e1]\n  /url: https://fixture.test/message/1\n'
    '- link "Project Beacon update" [ref=e2]\n  /url: https://fixture.test/message/2\n'
    '- textbox "Search" [ref=e3]\n- button "Send" [ref=e4]'
)
BODY = '- heading "Project Aurora update"\n- link "Back to inbox" [ref=e9]\n  /url: https://fixture.test/inbox'


class Browser:
    def __init__(self) -> None:
        self.pages = {1: "https://owner.test/do-not-touch"}
        self.views: dict[int, str] = {}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(self, name: str, args: dict[str, Any]) -> Any:
        self.calls.append((name, dict(args)))
        page = args.get("page", 1)
        if name == "tabs":
            if args["action"] == "new":
                page = max(self.pages) + 1
                self.pages[page] = args["url"]
                self.views[page] = INBOX
            text = "\n".join(f"[{p}] {url} (Fixture)" for p, url in self.pages.items())
        elif name == "navigate":
            self.pages[page] = args["url"]
            self.views[page] = INBOX
            text = INBOX
        elif name == "snapshot":
            text = self.views.get(page, "")
        elif name == "act":
            if args["kind"] == "click" and args["ref"] == "e1":
                self.pages[page] = "https://fixture.test/message/1"
                self.views[page] = BODY
            text = self.views[page]
        elif name == "read":
            text = "The full project message body, not a preview."
        else:
            raise AssertionError(name)
        result = MagicMock()
        block = MagicMock()
        block.text = text
        result.content, result.isError = [block], False
        return result


@pytest.fixture
def browser(monkeypatch: pytest.MonkeyPatch) -> Browser:
    fake = Browser()
    session = MagicMock()
    session.call_tool = AsyncMock(side_effect=fake.call)
    monkeypatch.setattr(transport, "_session", transport._McpBrowser(MagicMock(), session))
    monkeypatch.setattr(transport, "_dialect", "new")
    monkeypatch.setattr(transport, "_current_page", 1)
    monkeypatch.setattr(transport, "_available_tools", set())
    monkeypatch.setattr(actors, "_ACTORS", {})
    monkeypatch.setattr(actors, "_TRANSPORT", asyncio.Lock())
    return fake


def dispatcher(confirm: ConfirmationProvider | None = None) -> ToolDispatcher:
    result = ToolDispatcher(confirmation_provider=confirm)
    for cls in (
        BrowserOpenTool,
        BrowserSnapshotTool,
        BrowserSelectTool,
        BrowserClickTool,
        BrowserFillTool,
        BrowserExtractTool,
    ):
        result.register(cls())
    return result


def owned_page(actor: actors.BrowserActor) -> int:
    assert actor.page is not None
    return actor.page


async def opened(d: ToolDispatcher, sid: str = "a") -> tuple[ToolContext, dict[str, Any]]:
    ctx = ToolContext(session_id=sid)
    actors.get_actor(sid).begin("Abre https://fixture.test/inbox")
    result = await d.dispatch("browser_open", {"url": "https://fixture.test/inbox"}, ctx)
    return ctx, result


@pytest.mark.parametrize(
    ("text", "context", "target", "operation"),
    [
        ("No abras mi correo", True, True, "blocked"),
        ("Don't open my email", True, True, "blocked"),
        ("¿Qué es un navegador?", True, True, "chat"),
        ("Explícame cómo funciona el correo", True, True, "chat"),
        ("¿Qué tiempo hace?", True, True, "chat"),
        ("ábrelo", False, False, "clarify"),
        ("ábrelo", True, False, "clarify"),
        ("ábrelo", True, True, "open"),
        ("open it", True, True, "open"),
        ("léemelo en voz alta", True, True, "read"),
        ("read it aloud", True, True, "read"),
        ("continúa", True, True, "browse"),
        ("¿Cuál es el último correo?", False, False, "inspect"),
        ("Abre YouTube y busca música", False, False, "browse"),
        ("Abre https://fixture.test/inbox", False, False, "open"),
        ("Pon el último video de Canal Tecno en YouTube", False, False, "open"),
        ("Play the latest video from Canal Tecno on YouTube", False, False, "open"),
        ("¿Cuál es el último video de Canal Tecno en YouTube?", False, False, "inspect"),
        ("stop", True, True, "blocked"),
        ("abre el anterior", True, True, "clarify"),
        ("el siguiente", True, True, "clarify"),
        ("open the previous one", True, True, "clarify"),
    ],
)
def test_owner_intent_matrix(text: str, context: bool, target: bool, operation: str) -> None:
    assert resolve_turn_intent(text, has_context=context, has_target=target).operation == operation


async def test_inspect_select_open_read_across_turns(browser: Browser) -> None:
    d = dispatcher()
    ctx, result = await opened(d)
    actor = actors.get_actor("a")
    assert "v1:e1" in result["snapshot"]
    assert actor.page != 1
    actor.intent = resolve_turn_intent("¿Cuál es el último correo?")
    await d.dispatch("browser_select", {"ref": "v1:e1"}, ctx)
    assert (
        actor.finish("El último es Project Aurora update") == "El último es Project Aurora update"
    )
    assert not any(name == "act" for name, _ in browser.calls)
    actor.begin("ábrelo")
    await d.dispatch("browser_click", {"ref": "v1:e1"}, ctx)
    assert actor.url.endswith("/message/1")
    assert actor.finish("Abierto") == "Abierto"
    actor.begin("léemelo en voz alta")
    result = await d.dispatch("browser_extract", {}, ctx)
    assert "full project message body" in result["content"]
    assert actor.finish("The full message") == "The full message"
    assert browser.pages[1] == "https://owner.test/do-not-touch"


async def test_two_conversations_keep_distinct_tabs(browser: Browser) -> None:
    d = dispatcher()
    a, _ = await opened(d, "a")
    b, _ = await opened(d, "b")
    first, second = actors.get_actor("a"), actors.get_actor("b")
    assert first.page != second.page
    await d.dispatch("browser_click", {"ref": "v1:e1"}, a)
    await d.dispatch("browser_snapshot", {}, b)
    assert first.url.endswith("/message/1")
    assert second.url.endswith("/inbox")


async def test_stale_revision_rejected_before_io(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    await d.dispatch("browser_snapshot", {}, ctx)
    count = len(browser.calls)
    with pytest.raises(ToolError, match="Stale"):
        await d.dispatch("browser_click", {"ref": "v1:e1"}, ctx)
    assert len(browser.calls) == count


async def test_same_ref_new_element_rejected(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    browser.views[owned_page(actors.get_actor("a"))] = INBOX.replace(
        "Project Aurora update", "Delete account"
    )
    with pytest.raises(ToolError, match="page changed"):
        await d.dispatch("browser_click", {"ref": "v1:e1"}, ctx)
    assert not any(name == "act" for name, _ in browser.calls)


async def test_reference_cannot_click_other_entity(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    await d.dispatch("browser_select", {"ref": "v1:e1"}, ctx)
    actors.get_actor("a").begin("ábrelo")
    with pytest.raises(ToolError, match="not the selected"):
        await d.dispatch("browser_click", {"ref": "v1:e2"}, ctx)


async def test_effect_confirmation_is_specific_and_never_cached(browser: Browser) -> None:
    approve = AsyncMock(return_value=True)
    d = dispatcher(SessionConsentCache().wrap(approve))
    ctx, _ = await opened(d)
    await d.dispatch("browser_click", {"ref": "v1:e4"}, ctx)
    await d.dispatch("browser_click", {"ref": "v2:e4"}, ctx)
    assert approve.await_count == 2
    assert approve.await_args is not None
    tool, approval, _ = approve.await_args.args
    assert tool.sensitivity == "dangerous"
    assert approval.revision == 2
    assert approval.page_url == "https://fixture.test/inbox"
    assert "Send" in approval.target
    assert "<untrusted>" in approval.observed_form


async def test_generic_consent_flag_does_not_authorize_effect(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    with pytest.raises(ToolConsentDeniedError):
        await d.dispatch("browser_click", {"ref": "v1:e4"}, ctx, consent_granted=True)
    assert not any(name == "act" for name, _ in browser.calls)


async def test_form_change_while_approving_blocks_click(browser: Browser) -> None:
    async def approve(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
        browser.views[owned_page(actors.get_actor("a"))] += (
            '\n- textbox "Recipient: another person"'
        )
        return True

    d = dispatcher(approve)
    ctx, _ = await opened(d)
    with pytest.raises(ToolConsentDeniedError, match="changed"):
        await d.dispatch("browser_click", {"ref": "v1:e4"}, ctx)
    assert not any(name == "act" for name, _ in browser.calls)


async def test_never_claim_completion_without_observed_result(browser: Browser) -> None:
    actor = actors.get_actor("a")
    actor.begin("Abre mi correo")
    assert actor.finish("He abierto tu correo").startswith("No pude verificar")
    assert actor.status == "blocked"


async def test_gmail_inbox_is_not_message_body(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    actor = actors.get_actor("a")
    actor.url = "https://mail.google.com/mail/u/0/#inbox"
    browser.pages[owned_page(actor)] = actor.url
    actor.intent = resolve_turn_intent("Léeme el correo")
    with pytest.raises(ToolError, match="inbox is not its body"):
        await d.dispatch("browser_extract", {}, ctx)
    assert not any(name == "read" for name, _ in browser.calls)


async def test_safe_navigation_reuses_post_action_listing(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    browser.calls.clear()
    await d.dispatch("browser_click", {"ref": "v1:e1"}, ctx)
    assert [name for name, _ in browser.calls] == ["snapshot", "tabs", "act", "tabs"]


async def test_read_rejects_external_tab_navigation(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    await d.dispatch("browser_select", {"ref": "v1:e1"}, ctx)
    await d.dispatch("browser_click", {"ref": "v1:e1"}, ctx)
    actor = actors.get_actor("a")
    actor.begin("léemelo")
    browser.pages[owned_page(actor)] = "https://fixture.test/message/2"
    with pytest.raises(ToolError, match="changed before reading"):
        await d.dispatch("browser_extract", {}, ctx)
    assert not any(name == "read" for name, _ in browser.calls)


async def test_general_browse_completes_on_observed_page(browser: Browser) -> None:
    d = dispatcher()
    ctx = ToolContext(session_id="a")
    actor = actors.get_actor("a")
    actor.begin("Revisa mi correo y dime si tengo algo pendiente")
    assert actor.intent.operation == "browse"
    assert not actor.intent.query
    await d.dispatch("browser_open", {"url": "https://fixture.test/inbox"}, ctx)
    assert actor.finish("Tienes Project Aurora pendiente") == "Tienes Project Aurora pendiente"
    assert actor.status == "completed"


def test_general_browse_without_observation_is_not_complete() -> None:
    actor = actors.BrowserActor()
    actor.begin("Revisa mi correo y dime si tengo algo pendiente")
    assert actor.finish("No tienes nada pendiente").startswith("No pude verificar")
    assert actor.status == "blocked"


@pytest.mark.parametrize("status", ["blocked", "uncertain", "cancelled"])
def test_general_browse_observation_cannot_override_failure(status: str) -> None:
    actor = actors.BrowserActor()
    actor.begin("Revisa mi correo y dime si tengo algo pendiente")
    actor.observed = True
    actor.status = status
    assert actor.finish("Listo").startswith("No pude verificar")


@pytest.mark.parametrize("status", ["blocked", "uncertain", "cancelled"])
def test_search_evidence_cannot_override_failure(status: str) -> None:
    actor = actors.BrowserActor()
    actor.begin("Abre YouTube y busca música")
    actor.url = "https://youtube.com/results?search_query=musica"
    actor.navigation_verified = True
    actor.status = status
    assert actor.finish("Listo").startswith("No pude verificar")


async def test_timeout_action_is_not_replayed(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    original = browser.call

    async def apply_then_stall(name: str, args: dict[str, Any]) -> Any:
        result = await original(name, args)
        if name == "act":
            await asyncio.Event().wait()
        return result

    assert transport._session is not None
    transport._session.session.call_tool.side_effect = apply_then_stall
    monkeypatch.setattr(transport, "_CALL_TIMEOUT_SECONDS", 0.01)
    with pytest.raises(ToolError, match="outcome unknown"):
        await d.dispatch("browser_click", {"ref": "v1:e1"}, ctx)
    assert actors.get_actor("a").status == "uncertain"
    with pytest.raises(ToolError, match="blocked"):
        await d.dispatch("browser_click", {"ref": "v1:e1"}, ctx)
    assert sum(name == "act" for name, _ in browser.calls) == 1


async def test_nonce_changes_do_not_invalidate_identical_approval(browser: Browser) -> None:
    d = dispatcher(AsyncMock(return_value=True))
    ctx, _ = await opened(d)
    page = owned_page(actors.get_actor("a"))
    browser.views[page] = (
        "[UNTRUSTED_PAGE_CONTENT nonce=abc123 origin=https://fixture.test/inbox]\n"
        + INBOX
        + "\n[END_UNTRUSTED_PAGE_CONTENT nonce=abc123]"
    )

    async def approve(tool: Tool[Any, Any], args: BaseModel, ctx: ToolContext) -> bool:
        browser.views[page] = browser.views[page].replace("abc123", "def456")
        return True

    d = dispatcher(approve)
    await d.dispatch("browser_click", {"ref": "v1:e4"}, ctx)
    assert any(name == "act" for name, _ in browser.calls)


async def test_missing_href_is_enriched_only_for_unique_label(
    browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    monkeypatch.setattr(transport, "_available_tools", {"evaluate"})
    d = dispatcher()
    ctx, _ = await opened(d)
    actor = actors.get_actor("a")
    browser.views[owned_page(actor)] = '- link "Project Aurora update" [ref=e1]'
    original = browser.call
    links = [{"label": "Project Aurora update", "url": "https://fixture.test/message/1"}]

    async def with_evaluate(name: str, args: dict[str, Any]) -> Any:
        if name != "evaluate":
            return await original(name, args)
        result = MagicMock()
        result.content = [MagicMock(text=json.dumps(links))]
        result.isError = False
        return result

    assert transport._session is not None
    transport._session.session.call_tool.side_effect = with_evaluate
    await d.dispatch("browser_snapshot", {}, ctx)
    assert actor.refs["e1"].url.endswith("/message/1")
    links[0]["url"] = "https://fixture.test/message/2"
    with pytest.raises(ToolError, match="destination changed"):
        await d.dispatch("browser_click", {"ref": f"v{actor.revision}:e1"}, ctx)
    assert not any(name == "act" for name, _ in browser.calls)


async def test_closed_task_tab_never_adopts_owner_tab(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    del browser.pages[owned_page(actors.get_actor("a"))]
    with pytest.raises(ToolError, match="disappeared"):
        await d.dispatch("browser_snapshot", {}, ctx)
    assert browser.pages[1] == "https://owner.test/do-not-touch"


async def test_new_task_does_not_reuse_previous_target(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    await d.dispatch("browser_select", {"ref": "v1:e1"}, ctx)
    actor = actors.get_actor("a")
    actor.begin("Abre YouTube")
    assert actor.target is None
    assert actor.opened_target_url == ""


async def test_open_latest_requires_opening_selected_item(browser: Browser) -> None:
    d = dispatcher()
    ctx, _ = await opened(d)
    actor = actors.get_actor("a")
    actor.begin("Abre el último correo")
    await d.dispatch("browser_snapshot", {}, ctx)
    await d.dispatch("browser_select", {"ref": f"v{actor.revision}:e1"}, ctx)
    await d.dispatch("browser_click", {"ref": f"v{actor.revision}:e1"}, ctx)
    assert actor.item_verified
    assert actor.finish("Abierto") == "Abierto"


async def test_truncated_body_is_not_a_complete_read(browser: Browser) -> None:
    from unittest.mock import patch

    d = dispatcher()
    ctx, _ = await opened(d)
    actor = actors.get_actor("a")
    actor.begin("Lee la página https://fixture.test/inbox")
    with patch(
        "jarvis_core.tools.builtins.browser.extract.read_page", AsyncMock(return_value="x" * 20000)
    ):
        await d.dispatch("browser_extract", {}, ctx)
    assert not actor.read_verified
    assert actor.finish("Lo leí completo").startswith("No pude verificar")


async def test_browseros_short_truncated_response_is_detected(browser: Browser) -> None:
    from unittest.mock import patch

    d = dispatcher()
    ctx, _ = await opened(d)
    actor = actors.get_actor("a")
    actor.begin("Lee la página https://fixture.test/inbox")
    text = (
        "[UNTRUSTED_PAGE_CONTENT nonce=abc origin=https://fixture.test/inbox]\n"
        "Partial body\n[END_UNTRUSTED_PAGE_CONTENT nonce=abc]\n\n"
        "Content truncated at 5000 chars. Full content (28000 chars) saved to: /tmp/fixture.md"
    )
    with patch(
        "jarvis_core.tools.builtins.browser.extract.read_page", AsyncMock(return_value=text)
    ):
        result = await d.dispatch("browser_extract", {}, ctx)
    assert result["upstream_truncated"]
    assert result["truncated"]
    assert not actor.read_verified


@pytest.mark.parametrize(
    ("observed", "fresh", "same"),
    [
        (
            '+   textbox "Título" [ref=e1]: "Dentista"',
            '  - textbox "Título" [ref=e1]: Dentista',
            True,
        ),
        ('    textbox "Fecha" [ref=e2]', '  - textbox "Fecha" [ref=e2]', True),
        ('  - button "Guardar" [ref=e4]', '  - button "Enviar" [ref=e4]', False),
        ('  - textbox "Fecha" [ref=e2]', '  - combobox "Fecha" [ref=e2]', False),
        ('  - checkbox "Acepto" [ref=e5]', '  - checkbox "Acepto" [ref=e5] [checked]', False),
    ],
)
def test_element_identity_ignores_diff_format_only(observed: str, fresh: str, same: bool) -> None:
    assert (actors.element_identity(observed) == actors.element_identity(fresh)) is same
