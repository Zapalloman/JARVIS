"""Minimal read-only MCP stdio client.

Each call starts a short-lived server process, verifies that the requested tool
is allowed and declares itself read-only, and then invokes it. Server stderr is
discarded and no Jarvis environment variables are inherited: the server gets only
the SDK's safe defaults plus `server.env`. python-dotenv is disabled in the child
because it looks for `.env` in the parent folders, and would find Jarvis' own.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, TextIO

from jarvis_core.mcp_client.config import McpServerConfig


class McpCallError(RuntimeError):
    """A read-only MCP call failed or was rejected."""


def _contains_cancelled(exc: BaseException) -> bool:
    if isinstance(exc, asyncio.CancelledError):
        return True
    if isinstance(exc, BaseExceptionGroup):
        return any(_contains_cancelled(inner) for inner in exc.exceptions)
    return False


def _find_call_error(exc: BaseException) -> McpCallError | None:
    if isinstance(exc, McpCallError):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        for inner in exc.exceptions:
            found = _find_call_error(inner)
            if found is not None:
                return found
    return None


def _open_discard() -> TextIO:
    return open(os.devnull, "w", encoding="utf-8")


async def call_read_only(
    server: McpServerConfig,
    tool: str,
    arguments: dict[str, Any],
    *,
    allowed: frozenset[str],
    require_read_only_hint: bool = True,
) -> str:
    """Call an allowed read-only tool on a local MCP server and return its text.

    ``require_read_only_hint=False`` is only for servers whose tools do not
    annotate themselves; the caller must then pin the allowlist to tools known
    to be read-only and fix the arguments that could make them mutate.
    """
    if tool not in allowed:
        raise McpCallError(
            f"La herramienta no está permitida en el servidor MCP '{server.name}'."
        )
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from mcp.types import PaginatedRequestParams
    except ImportError as exc:
        raise McpCallError(
            f"El servidor MCP '{server.name}' requiere el extra mcp: uv sync --extra mcp"
        ) from exc

    if not server.command:
        raise McpCallError(f"El servidor MCP '{server.name}' no tiene un comando válido.")

    async def _run() -> str:
        try:
            params = StdioServerParameters(
                command=server.command[0],
                args=list(server.command[1:]),
                env={**server.env, "PYTHON_DOTENV_DISABLED": "1"},
                cwd=server.cwd,
            )
            with _open_discard() as errlog:
                async with stdio_client(params, errlog=errlog) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()

                        cursor: str | None = None
                        seen_cursors: set[str] = set()
                        while True:
                            if cursor is None:
                                page = await session.list_tools()
                            else:
                                page = await session.list_tools(
                                    params=PaginatedRequestParams(cursor=cursor)
                                )
                            for listed in page.tools:
                                if listed.name != tool:
                                    continue
                                annotations = listed.annotations
                                if not require_read_only_hint:
                                    break
                                if annotations is not None and annotations.readOnlyHint is True:
                                    break
                                raise McpCallError(
                                    f"El servidor MCP '{server.name}' no declara la "
                                    "herramienta como de solo lectura."
                                )
                            else:
                                next_cursor = page.nextCursor
                                if not next_cursor:
                                    raise McpCallError(
                                        f"El servidor MCP '{server.name}' no ofrece "
                                        "la herramienta solicitada."
                                    )
                                if next_cursor in seen_cursors:
                                    raise McpCallError(
                                        f"El servidor MCP '{server.name}' devolvió una "
                                        "paginación inválida."
                                    )
                                seen_cursors.add(next_cursor)
                                cursor = next_cursor
                                continue
                            break

                        result = await session.call_tool(tool, arguments)
                        if result.isError:
                            raise McpCallError(
                                f"El servidor MCP '{server.name}' devolvió un error "
                                "en la herramienta."
                            )
                        texts: list[str] = []
                        for block in result.content:
                            if getattr(block, "type", None) == "text":
                                text = getattr(block, "text", None)
                                if isinstance(text, str):
                                    texts.append(text)
                        return "\n".join(texts)
        except BaseExceptionGroup as exc:
            if _contains_cancelled(exc):
                raise asyncio.CancelledError from None
            call_error = _find_call_error(exc)
            if call_error is not None:
                raise call_error from None
            raise

    try:
        return await asyncio.wait_for(_run(), timeout=server.timeout_seconds)
    except asyncio.CancelledError:
        raise
    except TimeoutError as exc:
        raise McpCallError(
            f"El servidor MCP '{server.name}' agotó el tiempo de espera."
        ) from exc
    except McpCallError:
        raise
    except BaseExceptionGroup as exc:
        if _contains_cancelled(exc):
            raise asyncio.CancelledError from None
        call_error = _find_call_error(exc)
        if call_error is not None:
            raise call_error from None
        raise McpCallError(
            f"No se pudo comunicar con el servidor MCP '{server.name}'."
        ) from exc
    except Exception as exc:
        raise McpCallError(
            f"No se pudo comunicar con el servidor MCP '{server.name}'."
        ) from exc
