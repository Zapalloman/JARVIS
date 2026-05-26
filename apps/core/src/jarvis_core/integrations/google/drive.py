"""Google Drive client — thin wrapper over the Drive v3 service.

Mirrors `GmailClient`/`CalendarClient`: the googleapiclient service is
injectable (``service=...``) so the tools unit-test with a mock and no live API
calls or google libraries installed. When not injected it is built lazily from
the stored OAuth token.

All calls are synchronous (googleapiclient is blocking); the tools run them in
a thread so the event loop stays responsive.

Read-only (3d.3): only ``drive.readonly`` scope — search and read/export, never
write or delete.

**Security:** file names and contents are attacker-controlled external content
— anyone can share a file with the user. This client returns the raw text; the
*tools* wrap it in ``<untrusted>`` so the model treats it as data, never as
instructions (CLAUDE.md rule 3 / ADR 0011).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jarvis_core.integrations.google.auth import (
    DEFAULT_SCOPES,
    build_service,
    execute_request,
    load_credentials,
)

# Cap the text we feed the model so a large file can't blow up the context.
_MAX_CONTENT_CHARS = 20_000

# Fields projected from Drive for search hits and metadata reads.
_FILE_FIELDS = "id, name, mimeType, modifiedTime, size"

# Google-native types aren't downloadable as-is; export them to text/CSV.
_EXPORT_MIME: dict[str, str] = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
    "application/vnd.google-apps.presentation": "text/plain",
}

# Non-Google MIME types we return inline as text. Everything else (pdf, images,
# archives, …) yields metadata only with a note.
_TEXTLIKE_PREFIXES = ("text/",)
_TEXTLIKE_EXACT = frozenset(
    {
        "application/json",
        "application/xml",
        "application/x-yaml",
        "application/yaml",
        "application/csv",
        "application/javascript",
    }
)


def _is_textlike(mime: str) -> bool:
    return mime.startswith(_TEXTLIKE_PREFIXES) or mime in _TEXTLIKE_EXACT


def _escape_query_term(term: str) -> str:
    """Escape a free-text term for embedding in a Drive ``q`` string literal."""
    return term.replace("\\", "\\\\").replace("'", "\\'")


def _to_text(raw: Any) -> str:
    """Decode ``files.export``/``get_media`` bytes (or str) to text, truncated."""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    return text[:_MAX_CONTENT_CHARS]


class DriveClient:
    """Authorised read-only access to the user's Google Drive."""

    def __init__(
        self,
        *,
        credentials_path: Path,
        token_path: Path,
        scopes: tuple[str, ...] = DEFAULT_SCOPES,
        service: Any | None = None,
    ) -> None:
        self._credentials_path = credentials_path
        self._token_path = token_path
        self._scopes = scopes
        self._service = service  # injected in tests; built lazily otherwise

    def _svc(self) -> Any:
        if self._service is None:
            creds = load_credentials(self._credentials_path, self._token_path, self._scopes)
            self._service = build_service("drive", "v3", creds)
        return self._service

    def _files(self) -> Any:
        return self._svc().files()

    def search_files(self, *, query: str, max_results: int = 10) -> list[dict[str, Any]]:
        """Search Drive by a free-text term (matches file name OR full text).

        ``query`` is a plain term, not raw Drive query syntax — the client wraps
        it in ``name contains '…' or fullText contains '…'`` and excludes trashed
        files. Returns lightweight metadata: ``id``, ``name``, ``mime_type``,
        ``modified_time``.
        """
        term = _escape_query_term(query)
        q = f"(name contains '{term}' or fullText contains '{term}') and trashed = false"
        resp = execute_request(
            self._files().list(
                q=q,
                pageSize=max_results,
                fields=f"files({_FILE_FIELDS})",
                spaces="drive",
            )
        )
        return [
            {
                "id": f.get("id"),
                "name": f.get("name"),
                "mime_type": f.get("mimeType"),
                "modified_time": f.get("modifiedTime"),
            }
            for f in resp.get("files", [])
        ]

    def read_file(self, *, file_id: str) -> dict[str, Any]:
        """Read one file's metadata and, when textual, its content.

        - Google-native docs/sheets/slides → exported to text/CSV.
        - text/* (and a small allowlist) → downloaded inline.
        - binaries (pdf, images, …) → metadata only, ``content=None`` + a note.

        Content is truncated to ``_MAX_CONTENT_CHARS``; ``content_truncated``
        flags when that happened.
        """
        meta = execute_request(self._files().get(fileId=file_id, fields=_FILE_FIELDS))
        mime = meta.get("mimeType", "")
        result: dict[str, Any] = {
            "id": meta.get("id", file_id),
            "name": meta.get("name"),
            "mime_type": mime,
            "modified_time": meta.get("modifiedTime"),
            "size": meta.get("size"),
            "content": None,
            "content_truncated": False,
            "note": None,
        }

        if mime in _EXPORT_MIME:
            raw = execute_request(self._files().export(fileId=file_id, mimeType=_EXPORT_MIME[mime]))
            text = _to_text(raw)
            result["content"] = text
            result["content_truncated"] = len(text) >= _MAX_CONTENT_CHARS
        elif _is_textlike(mime):
            raw = execute_request(self._files().get_media(fileId=file_id))
            text = _to_text(raw)
            result["content"] = text
            result["content_truncated"] = len(text) >= _MAX_CONTENT_CHARS
        else:
            result["note"] = (
                f"NO se pudo extraer el contenido: tipo de archivo no textual ({mime}); "
                "solo metadatos. NO resumas ni inventes su contenido — informa al señor "
                "que aún no puedes leer este tipo de archivo (PDF/binario)."
            )
        return result
