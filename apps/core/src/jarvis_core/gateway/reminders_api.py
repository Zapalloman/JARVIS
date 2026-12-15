"""Reminders over HTTP for the PWA (paired devices only).

GET    /v1/reminders        → pending reminders and the last delivered ones
DELETE /v1/reminders/{id}   → cancel a pending reminder

Reminders are created by the owner's own words ("recuérdame …") in chat or
voice; the PWA lists them and can cancel them.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from jarvis_core.reminders import conversation

router = APIRouter(prefix="/v1/reminders", tags=["reminders"])


@router.get("")
async def list_reminders() -> dict[str, Any]:
    reminders = conversation.default_store().load()
    pending = sorted((r for r in reminders if not r.fired), key=lambda r: r.due_at)
    fired = sorted((r for r in reminders if r.fired), key=lambda r: r.fired, reverse=True)[:10]
    return {
        "pending": [{"id": r.id, "text": r.text, "due": r.due} for r in pending],
        "recent": [{"id": r.id, "text": r.text, "due": r.due, "fired": r.fired} for r in fired],
    }


@router.delete("/{reminder_id}", status_code=204)
async def cancel_reminder(reminder_id: str) -> None:
    if not conversation.default_store().cancel(reminder_id):
        raise HTTPException(status_code=404, detail="Unknown reminder.")
