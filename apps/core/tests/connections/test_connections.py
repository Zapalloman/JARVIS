"""Connections: catalog detection, the owner's list and guided sign-in (synthetic only)."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from jarvis_core.connections import browser as conn_browser
from jarvis_core.connections.catalog import CATALOG, get_template
from jarvis_core.connections.cli import parse_choice
from jarvis_core.connections.store import Connection, ConnectionStore


def test_catalog_ids_are_unique_and_urls_resolve() -> None:
    ids = [t.id for t in CATALOG]
    assert len(ids) == len(set(ids))
    for template in CATALOG:
        home, login = template.urls("https://u.example")
        assert home.startswith("https://")
        assert login.startswith("https://")


@pytest.mark.parametrize(
    ("service", "url", "text", "signed_out"),
    [
        ("gmail", "https://accounts.google.com/v3/signin/identifier?continue=x", "", True),
        ("gmail", "https://mail.google.com/mail/u/0/#inbox", "", False),
        ("outlook", "https://login.microsoftonline.com/common/oauth2", "", True),
        ("instagram", "https://www.instagram.com/accounts/login/?next=/", "", True),
        ("instagram", "https://www.instagram.com/", "", False),
        ("canvas", "https://u.instructure.com/login/canvas", "", True),
        ("github", "https://github.com/login?return_to=x", "", True),
        ("linkedin", "https://www.linkedin.com/authwall?trk=x", "", True),
        ("whatsapp", "https://web.whatsapp.com/", "Steps to log in … Scan the QR code", True),
        ("whatsapp", "https://web.whatsapp.com/", 'textbox "Search or start a new chat"', False),
        ("spotify", "https://open.spotify.com/", 'button "Log in" [ref=e4]', True),
        ("spotify", "https://open.spotify.com/", 'button "Tu biblioteca" [ref=e2]', False),
    ],
)
def test_signed_out_detection(service: str, url: str, text: str, signed_out: bool) -> None:
    assert get_template(service).is_signed_out(url, text) is signed_out


def test_store_adds_labels_accounts_and_keeps_file_private(tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "data" / "connections.json")
    first = store.add("gmail")
    work = store.add("gmail", "Gmail trabajo")
    again = store.add("gmail")
    canvas = store.add("canvas", "Canvas U", "u.instructure.com/")
    assert [c.id for c in store.load()] == ["gmail", "gmail-trabajo", "gmail-2", "canvas-u"]
    assert first.label == "Gmail"
    assert work.label == "Gmail trabajo"
    assert again.id == "gmail-2"
    assert canvas.base_url == "https://u.instructure.com"
    assert canvas.template_urls == ("https://u.instructure.com/", "https://u.instructure.com/login")
    mode = stat.S_IMODE((tmp_path / "data" / "connections.json").stat().st_mode)
    assert mode == 0o600
    store.update_status("gmail-trabajo", "signed_in")
    assert next(c for c in store.load() if c.id == "gmail-trabajo").status == "signed_in"
    assert store.remove("gmail-2")
    assert not store.remove("gmail-2")
    data = json.loads((tmp_path / "data" / "connections.json").read_text())
    assert len(data["connections"]) == 3


def test_store_requires_base_url_for_institution_services(tmp_path: Path) -> None:
    store = ConnectionStore(tmp_path / "connections.json")
    with pytest.raises(ValueError, match="dirección"):
        store.add("moodle")
    with pytest.raises(KeyError):
        store.add("not-a-service")


def test_parse_choice_accepts_lists_and_ranges() -> None:
    assert parse_choice("1, 3,5-7", 10) == [0, 2, 4, 5, 6]
    assert parse_choice("0,11,x,2,2", 10) == [1]
    assert parse_choice("", 10) == []


@pytest.mark.parametrize(
    ("url", "text", "status"),
    [
        ("https://mail.google.com/mail/u/0/", "", "signed_in"),
        ("https://accounts.google.com/v3/signin/challenge", "", "signed_out"),
        ("https://www.google.com/intl/es/gmail/about/", "", "unknown"),
        ("", "", "unknown"),
    ],
)
def test_classify_requires_the_service_host(url: str, text: str, status: str) -> None:
    gmail = Connection("gmail", "gmail", "Gmail")
    assert conn_browser.classify(gmail, url, text) == status


def test_classify_waits_for_text_detected_pages_to_render() -> None:
    whatsapp = Connection("whatsapp", "whatsapp", "WhatsApp Web")
    assert conn_browser.classify(whatsapp, "https://web.whatsapp.com/", "") == "unknown"
    loaded = 'textbox "Search or start a new chat"' + " chat" * 60
    assert conn_browser.classify(whatsapp, "https://web.whatsapp.com/", loaded) == "signed_in"


class _FakeBrowser:
    """Tabs whose URL follows a scripted sequence (e.g. login → inbox)."""

    def __init__(self, urls: list[str]) -> None:
        self.urls = urls
        self.pages: dict[int, str] = {1: "https://owner.test/keep"}
        self.closed: list[int] = []
        self.opened_background: list[bool] = []
        self.polls = 0

    async def list_pairs(self) -> list[tuple[int, str]]:
        if 2 in self.pages:
            self.pages[2] = self.urls[min(self.polls, len(self.urls) - 1)]
            self.polls += 1
        return list(self.pages.items())

    async def call(self, name: str, args: dict[str, object]) -> str:
        if args.get("action") == "new":
            self.pages[2] = str(args["url"])
            self.opened_background.append(bool(args["background"]))
        elif args.get("action") == "close":
            self.closed.append(int(args["page"]))  # type: ignore[call-overload]
            self.pages.pop(int(args["page"]), None)  # type: ignore[call-overload]
        return ""


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> _FakeBrowser:
    from jarvis_core.tools.builtins.browser import session

    fake = _FakeBrowser([])

    async def dialect() -> str:
        return "new"

    async def snapshot(page: int) -> str:
        return ""

    monkeypatch.setattr(session, "_list_pages_pairs", fake.list_pairs)
    monkeypatch.setattr(session, "call_tool", fake.call)
    monkeypatch.setattr(session, "_ensure_dialect", dialect)
    monkeypatch.setattr(session, "snapshot_page", snapshot)
    monkeypatch.setattr(conn_browser, "SETTLE_SECONDS", 0)
    monkeypatch.setattr(conn_browser, "POLL_SECONDS", 0)
    return fake


async def test_check_uses_a_background_tab_and_closes_only_it(fake: _FakeBrowser) -> None:
    fake.urls = ["https://accounts.google.com/v3/signin/identifier"]
    status = await conn_browser.check(Connection("gmail", "gmail", "Gmail"))
    assert status == "signed_out"
    assert fake.opened_background == [True]
    assert fake.closed == [2]
    assert 1 in fake.pages  # the owner's own tab is untouched


async def test_guided_sign_in_waits_until_the_service_is_reached(fake: _FakeBrowser) -> None:
    fake.urls = [
        "https://accounts.google.com/v3/signin/identifier",
        "https://accounts.google.com/v3/signin/challenge/pwd",
        "https://mail.google.com/mail/u/0/#inbox",
    ]
    status = await conn_browser.guide_sign_in(Connection("gmail", "gmail", "Gmail"))
    assert status == "signed_in"
    assert fake.opened_background == [False]
    assert fake.closed == [2]


async def test_guided_sign_in_gives_up_after_the_wait(fake: _FakeBrowser) -> None:
    fake.urls = ["https://www.instagram.com/accounts/login/"]
    status = await conn_browser.guide_sign_in(
        Connection("instagram", "instagram", "Instagram"), wait_seconds=0.01
    )
    assert status == "signed_out"


async def test_text_detected_services_also_read_the_page_text(
    fake: _FakeBrowser, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The accessibility snapshot omits paragraph text, so WhatsApp's QR wording
    # is only visible through the page text (found by scripts/e2e_connections.py).
    from jarvis_core.tools.builtins.browser import session

    reads: list[int] = []

    async def snapshot(page: int) -> str:
        return '- heading "WhatsApp Web"\n- paragraph\n' + "- paragraph\n" * 40

    async def read_page(page: int, selector: str | None = None) -> str:
        reads.append(page)
        return "Steps to log in\n1. Open WhatsApp on your phone"

    monkeypatch.setattr(session, "snapshot_page", snapshot)
    monkeypatch.setattr(session, "read_page", read_page)
    fake.urls = ["https://web.whatsapp.com/"]
    assert await conn_browser.check(Connection("w", "whatsapp", "WhatsApp Web")) == "signed_out"
    assert reads

    reads.clear()
    fake.polls = 0
    fake.urls = ["https://mail.google.com/mail/u/0/#inbox"]
    assert await conn_browser.check(Connection("gmail", "gmail", "Gmail")) == "signed_in"
    assert reads == []  # URL-detected services need no page text
