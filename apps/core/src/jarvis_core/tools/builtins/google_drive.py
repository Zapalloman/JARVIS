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
    name: str | None = Field(
        default=None,
        description=(
            "Nombre o fragmento del archivo a leer (ej. 'CV', 'contrato arriendo'). "
            "NO necesitas el nombre exacto ni el ID: busco y leo el que mejor coincida. "
            "Prefiere este campo cuando el señor pida un archivo por su nombre."
        ),
    )
    file_id: str | None = Field(
        default=None,
        description="ID exacto del archivo (de drive_search), solo si ya lo tienes.",
    )


class DriveReadTool(Tool[DriveReadArgs, dict[str, Any]]):
    name = "drive_read"
    description = (
        "Leer un archivo del Google Drive del señor por su NOMBRE o ID (solo lectura). "
        "Pasa `name` con el nombre o un fragmento (no hace falta exacto) y leo la mejor "
        "coincidencia en un solo paso. Docs/Sheets/Slides se exportan a texto; binarios "
        "(PDF/imágenes) solo metadatos."
    )
    args_schema = DriveReadArgs
    sensitivity = "safe"

    def __init__(self, client: DriveClient) -> None:
        self._client = client

    async def execute(self, args: DriveReadArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        try:
            file_id = args.file_id
            if not file_id:
                if not args.name:
                    raise ToolError("Indica el nombre (o el ID) del archivo a leer.")
                matches = await asyncio.to_thread(
                    self._client.search_files, query=args.name, max_results=1
                )
                if not matches:
                    return {
                        "found": False,
                        "message": f"No encontré ningún archivo que coincida con '{args.name}'.",
                    }
                file_id = matches[0]["id"]
            f = await asyncio.to_thread(self._client.read_file, file_id=file_id)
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
