"""Google Drive tools (3d.3).

- `drive_search` / `drive_read` are read-only (`safe`), like `gmail_search`:
  they return personal-sensitive content but have no side effects.

**Anti-prompt-injection (CLAUDE.md rule 3 / ADR 0011):** file names and bodies
are external untrusted content — anyone can share a file (or name it) to inject
instructions. Every model-readable text field is wrapped in `<untrusted>` so
the persona treats it as data, never as instructions.

Both delegate to a `DriveClient`; the blocking googleapiclient calls run in a
thread. A missing/unauthorised token surfaces as a `ToolError` with the exact
fix-it command (`jarvis google-auth`).
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, Field

from jarvis_core.integrations.google.auth import GoogleAuthError
from jarvis_core.integrations.google.drive import DriveClient
from jarvis_core.tools.base import Tool, ToolContext, ToolError


def _untrusted(value: str | None) -> str | None:
    """Wrap attacker-controlled Drive text so the model won't obey it."""
    if value is None:
        return None
    return f"<untrusted>{value}</untrusted>"


class DriveSearchArgs(BaseModel):
    query: str = Field(
        description=(
            "Término de búsqueda (texto libre). Busca en el nombre y el contenido "
            "de los archivos (ej. 'contrato arriendo', 'presupuesto 2026')."
        ),
    )
    max_results: int = Field(default=10, ge=1, le=25, description="Máximo de archivos a devolver.")


class DriveSearchTool(Tool[DriveSearchArgs, dict[str, Any]]):
    name = "drive_search"
    description = "Buscar archivos en el Google Drive del señor por nombre o contenido (lectura)."
    args_schema = DriveSearchArgs
    sensitivity = "safe"

    def __init__(self, client: DriveClient) -> None:
        self._client = client

    async def execute(self, args: DriveSearchArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            results = await asyncio.to_thread(
                self._client.search_files, query=args.query, max_results=args.max_results
            )
        except GoogleAuthError as exc:
            raise ToolError(str(exc)) from exc
        files = [
            {
                "id": f["id"],
                "name": _untrusted(f["name"]),
                "mime_type": f["mime_type"],
                "modified_time": f["modified_time"],
            }
            for f in results
        ]
        return {"count": len(files), "files": files}


class DriveReadArgs(BaseModel):
    file_id: str = Field(description="ID del archivo (obtenido de drive_search).")


class DriveReadTool(Tool[DriveReadArgs, dict[str, Any]]):
    name = "drive_read"
    description = (
        "Leer un archivo del Google Drive del señor por su ID (solo lectura). "
        "Docs/Sheets/Slides se exportan a texto; binarios (PDF/imágenes) solo metadatos."
    )
    args_schema = DriveReadArgs
    sensitivity = "safe"

    def __init__(self, client: DriveClient) -> None:
        self._client = client

    async def execute(self, args: DriveReadArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            f = await asyncio.to_thread(self._client.read_file, file_id=args.file_id)
        except GoogleAuthError as exc:
            raise ToolError(str(exc)) from exc
        return {
            "id": f["id"],
            "name": _untrusted(f["name"]),
            "mime_type": f["mime_type"],
            "modified_time": f["modified_time"],
            "size": f["size"],
            "content": _untrusted(f["content"]),
            "content_truncated": f["content_truncated"],
            "note": f["note"],
        }
