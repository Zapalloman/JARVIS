"""Reminders: parsing, storage, firing and owner commands (synthetic only)."""

from __future__ import annotations

import stat
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from jarvis_core.reminders import conversation, scheduler
from jarvis_core.reminders.conversation import handle_reminder_text
from jarvis_core.reminders.parse import parse_reminder
from jarvis_core.reminders.store import Reminder, ReminderStore

TZ = ZoneInfo("America/Santiago")
# Thursday 2026-12-03, 21:05.
NOW = datetime(2026, 12, 3, 21, 5, tzinfo=TZ)


@pytest.mark.parametrize(
    ("text", "wording", "due"),
    [
        ("Recuérdame a las 8 sacar la basura", "sacar la basura", datetime(2026, 12, 4, 8, 0)),
        ("recuérdame sacar la basura a las 8", "sacar la basura", datetime(2026, 12, 4, 8, 0)),
        (
            "Recuérdame en 20 minutos apagar el horno",
            "apagar el horno",
            datetime(2026, 12, 3, 21, 25),
        ),
        (
            "recuérdame en media hora revisar el correo",
            "revisar el correo",
            datetime(2026, 12, 3, 21, 35),
        ),
        ("recuérdame en 2 horas estudiar", "estudiar", datetime(2026, 12, 3, 23, 5)),
        (
            "Jarvis, avísame mañana a las 9:30 que llame al dentista",
            "llame al dentista",
            datetime(2026, 12, 4, 9, 30),
        ),
        (
            "recuérdame el martes a las 4 de la tarde pagar la luz",
            "pagar la luz",
            datetime(2026, 12, 8, 16, 0),
        ),
        (
            "Recuérdame a las 22:15 tomar la pastilla",
            "tomar la pastilla",
            datetime(2026, 12, 3, 22, 15),
        ),
        ("recuérdame a las 9 pm llamar a Ana", "llamar a Ana", datetime(2026, 12, 4, 21, 0)),
        ("recuérdame a las 7 hrs regar", "regar", datetime(2026, 12, 4, 7, 0)),
        ("remind me in 10 minutes to call mom", "call mom", datetime(2026, 12, 3, 21, 15)),
    ],
)
def test_parse(text: str, wording: str, due: datetime) -> None:
    request = parse_reminder(text, NOW)
    assert request is not None
    assert request.text == wording
    assert request.due == due.replace(tzinfo=TZ)


def test_ambiguous_hour_picks_the_next_one() -> None:
    morning = datetime(2026, 12, 3, 6, 0, tzinfo=TZ)
    noon = datetime(2026, 12, 3, 12, 0, tzinfo=TZ)
    request = parse_reminder("recuérdame a las 8 sacar la basura", morning)
    assert request is not None
    assert request.due.hour == 8
    assert request.due.day == 3
    request = parse_reminder("recuérdame a las 8 sacar la basura", noon)
    assert request is not None
    assert request.due.hour == 20
    assert request.due.day == 3


@pytest.mark.parametrize(
    "text",
    [
        "recuerda que prefiero té",
        "Recuérdame mañana comprar pan",  # no time
        "recuérdame hoy a las 7 algo",  # already past today
        "¿qué hora es?",
        "recuérdame a las 8",  # nothing to remember
    ],
)
def test_not_parsed(text: str) -> None:
    assert parse_reminder(text, NOW) is None


def test_store_is_private_and_orders_pending(tmp_path: Path) -> None:
    store = ReminderStore(tmp_path / "data" / "reminders.json")
    late = store.add("b", NOW + timedelta(hours=2))
    soon = store.add("a", NOW + timedelta(minutes=5))
    assert [r.id for r in store.pending()] == [soon.id, late.id]
    assert stat.S_IMODE((tmp_path / "data" / "reminders.json").stat().st_mode) == 0o600
    assert store.due(NOW) == []
    assert [r.id for r in store.due(NOW + timedelta(minutes=6))] == [soon.id]
    with pytest.raises(ValueError, match="timezone"):
        store.add("x", datetime(2026, 1, 1))
    assert store.cancel(late.id)
    assert not store.cancel(late.id)


async def test_fire_due_delivers_once_and_marks_late(tmp_path: Path) -> None:
    store = ReminderStore(tmp_path / "reminders.json")
    store.add("sacar la basura", NOW)
    store.add("después", NOW + timedelta(hours=1))
    store.add("atrasado", NOW - timedelta(hours=3))
    got: list[tuple[str, bool]] = []

    async def notifier(reminder: Reminder, late: bool) -> None:
        got.append((reminder.text, late))

    async def broken(reminder: Reminder, late: bool) -> None:
        raise RuntimeError("surface down")

    remove = scheduler.register_notifier(broken)
    remove_ok = scheduler.register_notifier(notifier)
    try:
        await scheduler.fire_due(store, NOW + timedelta(seconds=30))
        await scheduler.fire_due(store, NOW + timedelta(seconds=45))
    finally:
        remove()
        remove_ok()
    assert sorted(got) == [("atrasado", True), ("sacar la basura", False)]
    assert [r.text for r in store.pending()] == ["después"]


def test_commands_create_list_and_cancel(tmp_path: Path) -> None:
    store = ReminderStore(tmp_path / "reminders.json")
    reply = handle_reminder_text("Recuérdame a las 8 sacar la basura", now=NOW, store=store)
    assert reply is not None
    assert reply[0].content == "Listo: te recuerdo «sacar la basura» mañana a las 08:00."
    handle_reminder_text("recuérdame en 20 minutos apagar el horno", now=NOW, store=store)
    listed = handle_reminder_text("¿Qué recordatorios tengo?", now=NOW, store=store)
    assert listed is not None
    assert listed[0].content.splitlines() == [
        "Recordatorios pendientes:",
        "- hoy a las 21:25: apagar el horno",
        "- mañana a las 08:00: sacar la basura",
    ]
    cancelled = handle_reminder_text("cancela el recordatorio de la basura", now=NOW, store=store)
    assert cancelled is not None
    assert "sacar la basura" in cancelled[0].content
    assert [r.text for r in store.pending()] == ["apagar el horno"]


def test_reminder_without_a_time_asks_and_other_text_falls_through(tmp_path: Path) -> None:
    store = ReminderStore(tmp_path / "reminders.json")
    asked = handle_reminder_text("Recuérdame mañana comprar pan", now=NOW, store=store)
    assert asked is not None
    assert "¿A qué hora?" in asked[0].content
    assert store.load() == []
    assert handle_reminder_text("recuérdame qué te dije ayer", now=NOW, store=store) is None
    assert handle_reminder_text("hola Jarvis", now=NOW, store=store) is None


def test_reminders_api(client: TestClient) -> None:
    store = conversation.default_store()
    kept = store.add("apagar el horno", NOW + timedelta(minutes=20))
    gone = store.add("sacar la basura", NOW + timedelta(hours=11))
    body = client.get("/v1/reminders").json()
    assert [r["text"] for r in body["pending"]] == ["apagar el horno", "sacar la basura"]
    assert client.delete(f"/v1/reminders/{gone.id}").status_code == 204
    assert client.delete(f"/v1/reminders/{gone.id}").status_code == 404
    assert [r["id"] for r in client.get("/v1/reminders").json()["pending"]] == [kept.id]


def test_reminders_api_requires_a_paired_device(anon_client: TestClient) -> None:
    assert anon_client.get("/v1/reminders").status_code == 401


async def test_desktop_notifier_passes_text_as_an_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []

    class _Proc:
        async def wait(self) -> int:
            return 0

    async def fake_exec(*args: str, **_: object) -> _Proc:
        calls.append(args)
        return _Proc()

    monkeypatch.setattr("jarvis_core.reminders.scheduler.platform.system", lambda: "Darwin")
    monkeypatch.setattr(
        "jarvis_core.reminders.scheduler.shutil.which", lambda name: f"/usr/bin/{name}"
    )
    monkeypatch.setattr("jarvis_core.reminders.scheduler.asyncio.create_subprocess_exec", fake_exec)
    reminder = Reminder("r1", 'di "hola" \\ y sal', NOW.isoformat(), NOW.isoformat())
    await scheduler.desktop_notifier(reminder, late=False)
    assert calls[0][:2] == ("osascript", "-e")
    assert 'display notification "di \\"hola\\" \\\\ y sal"' in calls[0][2]
