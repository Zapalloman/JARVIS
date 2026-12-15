"""Owner reminder commands by chat or voice, handled without the LLM.

"Recuérdame a las 8 sacar la basura" → saved and confirmed with the resolved
time. "¿Qué recordatorios tengo?" lists pending ones. "Cancela el recordatorio
de la basura" removes the single pending one that matches.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo

from jarvis_core.config import get_settings
from jarvis_core.llm.base import ChatResponse
from jarvis_core.reminders.parse import DAY, ReminderRequest, parse_reminder
from jarvis_core.reminders.store import ReminderStore
from jarvis_core.router.classifier import Classification
from jarvis_core.router.policy import ProviderChoice, RoutingDecision

DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def default_store() -> ReminderStore:
    return ReminderStore(get_settings().data_dir / "reminders.json")


def _fold(text: str) -> str:
    folded = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in folded if unicodedata.category(c) != "Mn").strip(" ¿?¡!.")


_PREFIX = r"^(?:jarvis[, :]+)?(?:por favor[, ]+)?"
_LIST = re.compile(
    _PREFIX + r"(?:que|cuales) recordatorios tengo|(?:muestra|lista|ver) (?:mis )?recordatorios"
    r"|what reminders do i have|list my reminders"
)
_CANCEL = re.compile(
    _PREFIX
    + r"(?:cancela|borra|elimina|quita|cancel|delete)\s+(?:el |mi )?(?:recordatorio|reminder)"
    r"(?:\s+(?:de|del|para|que|sobre|about|to)\s+(?P<what>.+))?$"
)


def describe_due(due: datetime, now: datetime) -> str:
    days = (due.date() - now.date()).days
    clock = due.strftime("%H:%M")
    if days == 0:
        return f"hoy a las {clock}"
    if days == 1:
        return f"mañana a las {clock}"
    if 1 < days < 7:
        return f"el {DAYS[due.weekday()]} a las {clock}"
    return f"el {due.strftime('%d-%m-%Y')} a las {clock}"


def _now() -> datetime:
    zone = get_settings().timezone
    return datetime.now(ZoneInfo(zone)) if zone else datetime.now().astimezone()


def _decision() -> RoutingDecision:
    return RoutingDecision(
        classification=Classification("trivial", "personal-sensitive", "Owner reminder command"),
        primary=ProviderChoice("reminders", reason="Local reminder store"),
    )


def handle_reminder_text(
    text: str, *, now: datetime | None = None, store: ReminderStore | None = None
) -> tuple[ChatResponse, RoutingDecision] | None:
    """Reply to a reminder command, or None when the text is not one."""
    now = now or _now()
    folded = _fold(text)
    content: str | None = None
    if _LIST.match(folded):
        store = store or default_store()
        pending = store.pending()
        content = (
            "Recordatorios pendientes:\n"
            + "\n".join(f"- {describe_due(r.due_at, now)}: {r.text}" for r in pending)
            if pending
            else "No tienes recordatorios pendientes."
        )
    elif cancel := _CANCEL.match(folded):
        store = store or default_store()
        what = (cancel.group("what") or "").strip()
        pending = store.pending()
        matches = [r for r in pending if what and what in _fold(r.text)] if what else pending
        if len(matches) == 1:
            store.cancel(matches[0].id)
            content = f"Cancelé el recordatorio «{matches[0].text}»."
        elif not matches:
            content = "No encontré un recordatorio pendiente con eso."
        else:
            content = (
                "Hay varios que coinciden: "
                + "; ".join(f"«{r.text}» ({describe_due(r.due_at, now)})" for r in matches)
                + ". Dime cuál."
            )
    else:
        request: ReminderRequest | None = parse_reminder(text, now)
        if request is None:
            # "Recuérdame mañana comprar pan": a reminder without a time. Ask
            # rather than let the LLM claim one was set. Anything else
            # ("recuérdame qué te dije ayer") is a normal turn.
            if re.match(_PREFIX + r"(?:recuerdame|avisame)\b", folded) and DAY.search(folded):
                content = "¿A qué hora? Dímelo completo, por ejemplo «recuérdame mañana a las 9 …»."
            else:
                return None
        else:
            store = store or default_store()
            reminder = store.add(request.text, request.due)
            content = f"Listo: te recuerdo «{reminder.text}» {describe_due(request.due, now)}."
    return ChatResponse(content, "reminders-v1", "reminders"), _decision()
