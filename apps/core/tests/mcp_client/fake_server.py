"""Small real MCP stdio server used by client tests (synthetic data only)."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations

mcp = FastMCP("jarvis-fake-server")
READ_ONLY = ToolAnnotations(readOnlyHint=True)
WRITE = ToolAnnotations(readOnlyHint=False)


@mcp.tool(annotations=READ_ONLY)
def read_only(value: str = "hola") -> str:
    """Return the supplied synthetic text."""
    print("stderr-secret-line", file=sys.stderr)
    return value


@mcp.tool(annotations=WRITE)
def write_marker(path: str) -> str:
    """Write a synthetic marker file (a mutating tool)."""
    Path(path).write_text("written", encoding="utf-8")
    return "written"


@mcp.tool()
def unannotated() -> str:
    """Read-only in practice but without annotations."""
    return "no annotations"


@mcp.tool(annotations=READ_ONLY)
def raises() -> str:
    """Fail with server text that must not leak to the client."""
    raise RuntimeError("SERVER_SECRET_ERROR_TEXT")


@mcp.tool(annotations=READ_ONLY)
async def sleeps(seconds: float = 30.0) -> str:
    """Sleep for timeout and cancellation tests."""
    await asyncio.sleep(seconds)
    return "woke"


@mcp.tool(annotations=READ_ONLY)
def env_names() -> str:
    """Report existing environment variable names only."""
    return "\n".join(sorted(os.environ))


@mcp.tool(annotations=READ_ONLY, structured_output=False)
def multi_blocks() -> CallToolResult:
    """Return two text blocks and one image block that must be ignored."""
    return CallToolResult(
        content=[
            TextContent(type="text", text="uno"),
            ImageContent(type="image", data="AAAA", mimeType="image/png"),
            TextContent(type="text", text="dos"),
        ]
    )


@mcp.tool(annotations=READ_ONLY, structured_output=False)
def structured_info() -> CallToolResult:
    """Return structured content next to a human-readable summary."""
    return CallToolResult(
        content=[TextContent(type="text", text="Found 1 window.")],
        structuredContent={"windows": [{"window_id": 7, "z_index": 2}]},
    )


@mcp.tool(annotations=READ_ONLY)
def crash() -> str:
    """Abruptly terminate the server process."""
    os._exit(1)


if __name__ == "__main__":
    mcp.run(transport="stdio")
