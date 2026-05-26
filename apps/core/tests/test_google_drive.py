"""Tests for the Google Drive integration + tools (3d.3).

The googleapiclient service is mocked (chained `.files()...`), so these run
without live API calls, network or google libraries. The auth error path relies
on the token-file existence check (no google libs needed).
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from jarvis_core.integrations.google.drive import _MAX_CONTENT_CHARS, DriveClient
from jarvis_core.router.classifier import RuleBasedClassifier
from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins import DriveReadTool, DriveSearchTool

_FILES = [
    {
        "id": "f1",
        "name": "Contrato arriendo.pdf",
        "mimeType": "application/pdf",
        "modifiedTime": "2026-05-20T10:00:00Z",
        "size": "12345",
    },
    {
        "id": "f2",
        "name": "Notas.txt",
        "mimeType": "text/plain",
        "modifiedTime": "2026-05-21T11:00:00Z",
        "size": "42",
    },
]


def _mock_service(
    *,
    list_files: list | None = None,
    meta: dict | None = None,
    export_bytes: bytes | None = None,
    media_bytes: bytes | None = None,
) -> MagicMock:
    svc = MagicMock()
    files = svc.files.return_value
    files.list.return_value.execute.return_value = {"files": list_files or []}
    files.get.return_value.execute.return_value = meta or _FILES[0]
    files.export.return_value.execute.return_value = export_bytes or b""
    files.get_media.return_value.execute.return_value = media_bytes or b""
    return svc


def _client(svc: MagicMock) -> DriveClient:
    return DriveClient(
        credentials_path=Path("/nope/credentials.json"),
        token_path=Path("/nope/token.json"),
        service=svc,
    )


# ── DriveClient ─────────────────────────────────────────────────────────────


def test_search_builds_name_and_fulltext_query() -> None:
    svc = _mock_service(list_files=_FILES)
    results = _client(svc).search_files(query="contrato", max_results=5)
    assert len(results) == 2
    assert results[0]["name"] == "Contrato arriendo.pdf"
    assert results[0]["mime_type"] == "application/pdf"
    kwargs = svc.files.return_value.list.call_args.kwargs
    assert "name contains 'contrato'" in kwargs["q"]
    assert "fullText contains 'contrato'" in kwargs["q"]
    assert "trashed = false" in kwargs["q"]
    assert kwargs["pageSize"] == 5


def test_search_escapes_single_quotes() -> None:
    svc = _mock_service(list_files=[])
    _client(svc).search_files(query="o'brien")
    q = svc.files.return_value.list.call_args.kwargs["q"]
    assert "o\\'brien" in q


def test_read_exports_google_doc_to_text() -> None:
    meta = {
        "id": "d1",
        "name": "Mi Doc",
        "mimeType": "application/vnd.google-apps.document",
        "modifiedTime": "2026-05-22T09:00:00Z",
        "size": None,
    }
    svc = _mock_service(meta=meta, export_bytes=b"Contenido del documento.")
    out = _client(svc).read_file(file_id="d1")
    assert out["content"] == "Contenido del documento."
    assert out["content_truncated"] is False
    assert out["note"] is None
    # Google Docs export as text/plain.
    assert svc.files.return_value.export.call_args.kwargs["mimeType"] == "text/plain"


def test_read_exports_sheet_to_csv() -> None:
    meta = {
        "id": "s1",
        "name": "Hoja",
        "mimeType": "application/vnd.google-apps.spreadsheet",
        "modifiedTime": "2026-05-22T09:00:00Z",
        "size": None,
    }
    svc = _mock_service(meta=meta, export_bytes=b"a,b\n1,2\n")
    out = _client(svc).read_file(file_id="s1")
    assert out["content"] == "a,b\n1,2\n"
    assert svc.files.return_value.export.call_args.kwargs["mimeType"] == "text/csv"


def test_read_downloads_text_file_inline() -> None:
    meta = {
        "id": "f2",
        "name": "Notas.txt",
        "mimeType": "text/plain",
        "modifiedTime": "2026-05-21T11:00:00Z",
        "size": "42",
    }
    svc = _mock_service(meta=meta, media_bytes=b"hola mundo")
    out = _client(svc).read_file(file_id="f2")
    assert out["content"] == "hola mundo"
    svc.files.return_value.get_media.assert_called_once()


def test_read_binary_returns_metadata_only_with_note() -> None:
    svc = _mock_service(meta=_FILES[0])  # application/pdf
    out = _client(svc).read_file(file_id="f1")
    assert out["content"] is None
    assert out["note"] is not None
    assert "no textual" in out["note"]
    svc.files.return_value.export.assert_not_called()
    svc.files.return_value.get_media.assert_not_called()


def test_read_truncates_long_content() -> None:
    meta = {
        "id": "f2",
        "name": "big.txt",
        "mimeType": "text/plain",
        "modifiedTime": "2026-05-21T11:00:00Z",
        "size": None,
    }
    big = b"x" * (_MAX_CONTENT_CHARS + 500)
    svc = _mock_service(meta=meta, media_bytes=big)
    out = _client(svc).read_file(file_id="f2")
    assert len(out["content"]) == _MAX_CONTENT_CHARS
    assert out["content_truncated"] is True


# ── Tools ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_search_tool_wraps_names_in_untrusted() -> None:
    tool = DriveSearchTool(_client(_mock_service(list_files=_FILES)))
    out = await tool.execute(tool.args_schema(query="contrato"), ToolContext())
    assert out["count"] == 2
    f = out["files"][0]
    assert f["name"] == "<untrusted>Contrato arriendo.pdf</untrusted>"
    assert f["id"] == "f1"  # ids are not wrapped
    assert f["mime_type"] == "application/pdf"


@pytest.mark.asyncio
async def test_read_tool_wraps_content_and_name() -> None:
    meta = {
        "id": "d1",
        "name": "Mi Doc",
        "mimeType": "application/vnd.google-apps.document",
        "modifiedTime": "2026-05-22T09:00:00Z",
        "size": None,
    }
    svc = _mock_service(meta=meta, export_bytes=b"cuerpo")
    out = await DriveReadTool(_client(svc)).execute(
        DriveReadTool.args_schema(file_id="d1"), ToolContext()
    )
    assert out["content"] == "<untrusted>cuerpo</untrusted>"
    assert out["name"] == "<untrusted>Mi Doc</untrusted>"


@pytest.mark.asyncio
async def test_read_tool_by_name_searches_then_reads() -> None:
    # Voice-friendly path (KI: exact id/name infeasible by voice): name given,
    # no file_id -> search the top match -> read it, all in one tool call.
    svc = _mock_service(list_files=[_FILES[1]], meta=_FILES[1], media_bytes=b"contenido")
    out = await DriveReadTool(_client(svc)).execute(
        DriveReadTool.args_schema(name="notas"), ToolContext()
    )
    assert out["content"] == "<untrusted>contenido</untrusted>"
    assert "notas" in svc.files.return_value.list.call_args.kwargs["q"]


@pytest.mark.asyncio
async def test_read_tool_by_name_reports_not_found() -> None:
    svc = _mock_service(list_files=[])
    out = await DriveReadTool(_client(svc)).execute(
        DriveReadTool.args_schema(name="inexistente"), ToolContext()
    )
    assert out["found"] is False
    assert "inexistente" in out["message"]


@pytest.mark.asyncio
async def test_read_tool_requires_name_or_id() -> None:
    svc = _mock_service()
    with pytest.raises(ToolError, match="nombre"):
        await DriveReadTool(_client(svc)).execute(DriveReadTool.args_schema(), ToolContext())


def test_tool_sensitivities_are_safe() -> None:
    assert DriveSearchTool.sensitivity == "safe"
    assert DriveReadTool.sensitivity == "safe"


@pytest.mark.asyncio
async def test_search_tool_surfaces_setup_error_as_toolerror() -> None:
    client = DriveClient(
        credentials_path=Path("/nope/credentials.json"),
        token_path=Path("/nope/token.json"),
    )
    tool = DriveSearchTool(client)
    with pytest.raises(ToolError, match="google-auth"):
        await tool.execute(tool.args_schema(query="x"), ToolContext())


@pytest.mark.asyncio
async def test_classifier_routes_drive_queries_to_action() -> None:
    c = RuleBasedClassifier()
    for phrase in [
        "busca un archivo en mi drive",
        "léeme el documento de presupuesto",
        "muéstrame los archivos de la carpeta",
    ]:
        r = await c.classify(phrase)
        assert r.needs_action_tool is True, phrase
        assert r.needs_realtime is False, phrase
