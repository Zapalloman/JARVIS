"""File I/O tools sandboxed to the configured workspace.

FileReadTool  — read a file (sensitivity: safe, no confirmation needed).
FileWriteTool — write or append to a file (sensitivity: confirm).

Both tools enforce strict path-traversal prevention: any `path` argument that
resolves outside the workspace raises `ToolError` immediately, before any I/O.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from jarvis_core.tools.base import Tool, ToolContext, ToolError

_MAX_READ_BYTES = 1_000_000  # 1 MB guard — avoids loading giant files into context


def _resolve_safe(workspace: Path, user_path: str) -> Path:
    """Resolve *user_path* relative to *workspace*, raising ToolError on escape."""
    resolved = (workspace / user_path).resolve()
    try:
        resolved.relative_to(workspace.resolve())
    except ValueError:
        raise ToolError(
            f"Path {user_path!r} resolves outside the workspace " f"({workspace}). Access denied."
        ) from None
    return resolved


# ── FileReadTool ──────────────────────────────────────────────────────────────


class FileReadArgs(BaseModel):
    path: str = Field(description="File path relative to the workspace.")
    encoding: str = Field(default="utf-8", description="Text encoding (default utf-8).")


class FileReadTool(Tool[FileReadArgs, dict[str, Any]]):
    """Read a text file from the workspace. Returns the file content as a string."""

    name = "file_read"
    description = "Read the contents of a file inside the workspace directory."
    args_schema = FileReadArgs
    sensitivity = "safe"

    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace

    async def execute(self, args: FileReadArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        path = _resolve_safe(self._workspace, args.path)
        if not path.exists():
            raise ToolError(f"File not found: {args.path!r}")
        if not path.is_file():
            raise ToolError(f"Path is not a file: {args.path!r}")

        size = path.stat().st_size
        if size > _MAX_READ_BYTES:
            raise ToolError(
                f"File too large to read into context ({size:,} bytes > "
                f"{_MAX_READ_BYTES:,} limit). Use shell_run with head/tail instead."
            )

        content = path.read_text(encoding=args.encoding, errors="replace")
        return {
            "path": str(path.relative_to(self._workspace)),
            "content": content,
            "size": size,
            "encoding": args.encoding,
        }


# ── FileWriteTool ─────────────────────────────────────────────────────────────


class FileWriteArgs(BaseModel):
    path: str = Field(description="File path relative to the workspace.")
    content: str = Field(
        description=(
            "The FULL literal text body to write to the file. This must be "
            "the actual content (the lines/paragraphs/data the user wants "
            "saved), NOT a description, summary, or placeholder. "
            "Example: if the user asks 'save these SpaceX headlines to my "
            "notes', `content` must contain the actual headlines text — "
            "NOT a sentence like 'this file contains SpaceX headlines'. "
            "If you do not have the actual content available, do not call "
            "this tool — go fetch it first (e.g. via web_search)."
        )
    )
    mode: Literal["overwrite", "append"] = Field(
        default="overwrite",
        description="'overwrite' replaces the file; 'append' adds to the end.",
    )
    encoding: str = Field(default="utf-8", description="Text encoding (default utf-8).")


class FileWriteTool(Tool[FileWriteArgs, dict[str, Any]]):
    """Write or append text to a file inside the workspace."""

    name = "file_write"
    description = (
        "Write or append text to a file inside the user's workspace. Use "
        "this whenever the user asks to save, store, write, append, log, "
        "or record something to a note, file, or document (e.g. 'guarda "
        "esto en mis notas', 'save this to my notes'). Parent directories "
        "are created automatically. Requires user confirmation before the "
        "write happens."
    )
    args_schema = FileWriteArgs
    sensitivity = "confirm"

    def __init__(self, workspace: Path) -> None:
        self._workspace = workspace

    async def execute(self, args: FileWriteArgs, ctx: ToolContext) -> dict[str, Any]:
        del ctx
        path = _resolve_safe(self._workspace, args.path)
        path.parent.mkdir(parents=True, exist_ok=True)

        open_mode = "w" if args.mode == "overwrite" else "a"
        path.open(open_mode, encoding=args.encoding).write(args.content)

        return {
            "path": str(path.relative_to(self._workspace)),
            "bytes_written": len(args.content.encode(args.encoding)),
            "mode": args.mode,
        }
