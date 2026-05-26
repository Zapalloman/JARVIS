"""Google Gmail tools (3d.2).

- `gmail_search` / `gmail_read` are read-only (`safe`), like `recall`: they
  return personal-sensitive content but have no side effects.
- `gmail_draft` saves a draft in the user's account (recoverable) → `confirm`.
- `gmail_send` sends mail to a third party (irreversible, external) → `dangerous`.

**Anti-prompt-injection (CLAUDE.md rule 3 / ADR 0011):** email subjects,
senders and bodies are external untrusted content — anyone can email the user.
Every model-readable text field is wrapped in `<untrusted>` so the persona
treats it as data, never as instructions.

All delegate to a `GmailClient`; the blocking googleapiclient calls run in a
thread. A missing/unauthorised token surfaces as a `ToolError` with the exact
fix-it command (`jarvis google-auth`).
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.integrations.google.auth import GoogleAuthError
from jarvis_core.integrations.google.gmail import GmailClient
from jarvis_core.tools.base import Tool, ToolContext, ToolError


def _untrusted(value: str | None) -> str | None:
    """Wrap attacker-controlled email text so the model won't obey it."""
    if value is None:
        return None
    return f"<untrusted>{value}</untrusted>"


class GmailSearchArgs(BaseModel):
    query: str = Field(
        description="Consulta estilo Gmail (ej. 'from:banco is:unread', 'asunto factura').",
    )
    max_results: int = Field(default=10, ge=1, le=25, description="Máximo de mensajes a devolver.")


class GmailSearchTool(Tool[GmailSearchArgs, dict[str, Any]]):
    name = "gmail_search"
    description = "Buscar correos en el Gmail del señor (solo lectura)."
    args_schema = GmailSearchArgs
    sensitivity = "safe"

    def __init__(self, client: GmailClient) -> None:
        self._client = client

    async def execute(self, args: GmailSearchArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            results = await asyncio.to_thread(
                self._client.search_messages, query=args.query, max_results=args.max_results
            )
        except GoogleAuthError as exc:
            raise ToolError(str(exc)) from exc
        messages = [
            {
                "id": m["id"],
                "from": _untrusted(m["from"]),
                "subject": _untrusted(m["subject"]),
                "date": m["date"],
                "snippet": _untrusted(m["snippet"]),
            }
            for m in results
        ]
        return {"count": len(messages), "messages": messages}


class GmailReadArgs(BaseModel):
    message_id: str = Field(description="ID del mensaje (obtenido de gmail_search).")


class GmailReadTool(Tool[GmailReadArgs, dict[str, Any]]):
    name = "gmail_read"
    description = "Leer un correo completo del Gmail del señor por su ID (solo lectura)."
    args_schema = GmailReadArgs
    sensitivity = "safe"

    def __init__(self, client: GmailClient) -> None:
        self._client = client

    async def execute(self, args: GmailReadArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            msg = await asyncio.to_thread(self._client.read_message, message_id=args.message_id)
        except GoogleAuthError as exc:
            raise ToolError(str(exc)) from exc
        return {
            "id": msg["id"],
            "from": _untrusted(msg["from"]),
            "to": _untrusted(msg["to"]),
            "subject": _untrusted(msg["subject"]),
            "date": msg["date"],
            "body": _untrusted(msg["body"]),
        }


class GmailDraftArgs(BaseModel):
    to: str = Field(description="Destinatario(s), separados por coma.")
    subject: str = Field(description="Asunto del correo.")
    body: str = Field(description="Cuerpo del correo en texto plano.")


class GmailDraftTool(Tool[GmailDraftArgs, dict[str, Any]]):
    name = "gmail_draft"
    description = (
        "Guardar un BORRADOR de correo (NO lo envía; queda en Borradores). "
        "Úsalo SOLO si el señor pide explícitamente un borrador, no para 'enviar'/'mandar'."
    )
    args_schema = GmailDraftArgs
    sensitivity = "confirm"

    def __init__(self, client: GmailClient) -> None:
        self._client = client

    async def execute(self, args: GmailDraftArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            draft = await asyncio.to_thread(
                self._client.create_draft, to=args.to, subject=args.subject, body=args.body
            )
        except GoogleAuthError as exc:
            raise ToolError(str(exc)) from exc
        return {"drafted": True, "draft": draft}


class GmailSendArgs(BaseModel):
    to: str = Field(description="Destinatario(s), separados por coma.")
    subject: str = Field(description="Asunto del correo.")
    body: str = Field(description="Cuerpo del correo en texto plano.")


class GmailSendTool(Tool[GmailSendArgs, dict[str, Any]]):
    name = "gmail_send"
    description = (
        "ENVIAR un correo de inmediato desde el Gmail del señor. Úsalo cuando pida "
        "'enviar'/'mandar' un correo. Irreversible — requiere confirmación."
    )
    args_schema = GmailSendArgs
    sensitivity = "dangerous"

    def __init__(self, client: GmailClient) -> None:
        self._client = client

    async def execute(self, args: GmailSendArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            sent = await asyncio.to_thread(
                self._client.send_message, to=args.to, subject=args.subject, body=args.body
            )
        except GoogleAuthError as exc:
            raise ToolError(str(exc)) from exc
        return {"sent": True, "message": sent}
