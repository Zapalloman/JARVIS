"""File loaders for the ingest pipeline.

Supported formats:
  .txt, .md — plain UTF-8 text (encoding errors replaced)
  .pdf       — text extracted via pypdf (page by page)

Returns raw text as a single string. Layout is preserved where possible but
decorative whitespace is collapsed between pages.
"""

from __future__ import annotations

from pathlib import Path

from jarvis_core.tools.base import ToolError

_SUPPORTED = {".txt", ".md", ".pdf"}


def load_file(path: Path) -> str:
    """Load *path* and return its text content.

    Raises `ToolError` for unsupported extensions or unreadable files.
    """
    suffix = path.suffix.lower()
    if suffix not in _SUPPORTED:
        raise ToolError(
            f"Unsupported file type {suffix!r}. Supported: {sorted(_SUPPORTED)}"
        )
    if not path.exists():
        raise ToolError(f"File not found: {path}")
    if not path.is_file():
        raise ToolError(f"Not a file: {path}")

    if suffix == ".pdf":
        return _load_pdf(path)
    return path.read_text(encoding="utf-8", errors="replace")


def _load_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ToolError(
            "pypdf is not installed. Run: pip install 'pypdf>=4.0'"
        ) from exc

    reader = PdfReader(str(path))
    pages: list[str] = []
    for page in reader.pages:
        text = page.extract_text() or ""
        if text.strip():
            pages.append(text.strip())
    if not pages:
        raise ToolError(f"Could not extract any text from PDF: {path}")
    return "\n\n".join(pages)


def walk_directory(root: Path, extensions: set[str] | None = None) -> list[Path]:
    """Recursively collect files under *root* matching *extensions*.

    Default extensions: all supported types.
    """
    exts = extensions or _SUPPORTED
    return sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in exts)
