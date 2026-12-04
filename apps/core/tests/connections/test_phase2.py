"""Conexiones phase 2: sign-in walls in browser tasks and owner chat commands."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from jarvis_core.connections import browser as conn_browser
from jarvis_core.connections import service
from jarvis_core.connections.conversation import connection_request, handle_connection_request
from jarvis_core.connections.detect import find_wall
from jarvis_core.connections.store import Connection, ConnectionStore
from jarvis_core.tools.builtins.browser.actor import BrowserActor


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ConnectionStore:
    s = ConnectionStore(tmp_path / "connections.json")
    monkeypatch.setattr(service, "default_store", lambda: s)
    return s


# ── Sign-in walls ──────────────────────────────────────────────────────


def test_listed_connection_wall_is_named_and_marked_signed_out(store: ConnectionStore) -> None:
    store.add("canvas", "Canvas U", "u.instructure.com")
    wall = find_wall("https://u.instructure.com/login/canvas", store=store)
    assert wall is not None
    assert wall.connection_id == "canvas-u"
    assert "reconecta Canvas U" in wall.message()


def test_google_sign_in_is_told_apart_by_its_return_url(store: ConnectionStore) -> None:
    store.add("gmail")
    store.add("google_calendar")
    url = (
        "https://accounts.google.com/v3/signin/identifier?"
        "continue=https%3A%2F%2Fcalendar.google.com%2Fcalendar%2F&service=cl"
    )
    wall = find_wall(url, store=store)
    assert wall is not None
    assert wall.connection_id == "google-calendar"
    # No return URL: the page the task came from decides.
    wall = find_wall(
        "https://accounts.google.com/v3/signin/identifier",
        previous_url="https://mail.google.com/mail/u/0/",
        store=store,
    )
    assert wall is not None
    assert wall.connection_id == "gmail"


def test_catalog_service_not_in_the_list_is_offered(store: ConnectionStore) -> None:
    wall = find_wall("https://www.instagram.com/accounts/login/?next=/", store=store)
    assert wall is not None
    assert wall.connection_id == ""
    assert wall.service == "instagram"
    assert "conecta Instagram" in wall.message()


def test_unknown_site_sign_in_suggests_custom_connection(store: ConnectionStore) -> None:
    assert (
        find_wall("https://portal.example.edu/login?next=/notas", "- heading", store=store) is None
    )
    wall = find_wall(
        "https://portal.example.edu/login?next=/notas",
        '- textbox "Contraseña"\n- button "Ingresar"',
        store=store,
    )
    assert wall is not None
    assert wall.host == "portal.example.edu"
    assert "Otro sitio" in wall.message()


@pytest.mark.parametrize(
    "url",
    [
        "https://mail.google.com/mail/u/0/#inbox",
        "https://www.youtube.com/watch?v=abc",
        "https://es.wikipedia.org/wiki/Login",
        "about:blank",
        "",
    ],
)
def test_ordinary_pages_are_not_walls(store: ConnectionStore, url: str) -> None:
    store.add("gmail")
    assert find_wall(url, store=store) is None


def test_actor_reports_the_wall_instead_of_a_generic_failure(store: ConnectionStore) -> None:
    store.add("gmail", "Gmail trabajo")
    actor = BrowserActor()
    actor.begin("Revisa mi correo y dime si tengo algo pendiente")
    actor.observe({"snapshot": '- link "Inbox"'}, "https://mail.google.com/mail/u/0/")
    assert actor.sign_in_wall is None
    actor.observe(
        {"snapshot": '- textbox "Email or phone"'},
        "https://accounts.google.com/v3/signin/identifier",
    )
    reply = actor.finish("No tienes nada pendiente")
    assert "Gmail trabajo" in reply
    assert "reconecta" in reply
    assert actor.status == "blocked"
    assert store.load()[0].status == "signed_out"


def test_actor_wall_clears_once_the_task_moves_on(store: ConnectionStore) -> None:
    actor = BrowserActor()
    actor.begin("Revisa mi correo y dime si tengo algo pendiente")
    actor.observe({"snapshot": '- textbox "Email"'}, "https://accounts.google.com/v3/signin/x")
    actor.observe({"snapshot": '- link "Inbox"'}, "https://mail.google.com/mail/u/0/")
    assert actor.sign_in_wall is None
    assert actor.finish("Nada pendiente") == "Nada pendiente"


# ── Chat / voice commands ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "target"),
    [
        ("conecta mi Canvas", "canvas"),
        ("Jarvis, reconecta Gmail trabajo", "gmail trabajo"),
        ("reconéctame a WhatsApp", "whatsapp"),
        ("inicia sesión en mi cuenta de Spotify", "spotify"),
        ("connect my outlook", "outlook"),
    ],
)
def test_sign_in_commands(text: str, target: str) -> None:
    request = connection_request(text)
    assert request is not None
    assert request.operation == "sign_in"
    assert request.target == target


@pytest.mark.parametrize(
    "text",
    [
        "cómo conecto mi gmail?",
        "no conectes nada",
        "conéctate a internet",
        "Recuerda que uso Canvas",
    ],
)
def test_non_commands(text: str) -> None:
    assert connection_request(text) is None


def test_list_command() -> None:
    for text in ("¿Qué servicios tengo conectados?", "muestra mis conexiones"):
        request = connection_request(text)
        assert request is not None
        assert request.operation == "list"


async def _sign_in_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    async def fake_guide(connection: Connection, **_: Any) -> str:
        calls.append(connection.id)
        await asyncio.sleep(0.05)
        return "signed_in"

    monkeypatch.setattr(conn_browser, "guide_sign_in", fake_guide)
    return calls


async def test_sign_in_command_adds_a_catalog_service_and_opens_its_page(
    store: ConnectionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = await _sign_in_calls(monkeypatch)
    reply = handle_connection_request(connection_request("conecta Gmail"), store)  # type: ignore[arg-type]
    assert reply is not None
    assert "Abrí la página de inicio de sesión de Gmail" in reply[0].content
    again = handle_connection_request(connection_request("conecta Gmail"), store)  # type: ignore[arg-type]
    assert again is not None
    assert "Ya tengo abierta" in again[0].content
    listed = handle_connection_request(connection_request("muestra mis conexiones"), store)  # type: ignore[arg-type]
    assert listed is not None
    assert "esperando que inicies sesión" in listed[0].content
    await asyncio.sleep(0.15)
    assert calls == ["gmail"]
    assert store.load()[0].status == "signed_in"


async def test_sign_in_command_prefers_the_owner_label(
    store: ConnectionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = await _sign_in_calls(monkeypatch)
    store.add("gmail")
    store.add("gmail", "Gmail trabajo")
    reply = handle_connection_request(connection_request("reconecta gmail trabajo"), store)  # type: ignore[arg-type]
    assert reply is not None
    assert "Gmail trabajo" in reply[0].content
    await asyncio.sleep(0.1)
    assert calls == ["gmail-trabajo"]


async def test_institution_service_asks_for_its_address(store: ConnectionStore) -> None:
    reply = handle_connection_request(connection_request("conecta mi Canvas"), store)  # type: ignore[arg-type]
    assert reply is not None
    assert "dirección" in reply[0].content
    assert store.load() == []


async def test_unknown_target_falls_through_to_the_normal_turn(store: ConnectionStore) -> None:
    assert handle_connection_request(connection_request("conecta la impresora 3D"), store) is None  # type: ignore[arg-type]
