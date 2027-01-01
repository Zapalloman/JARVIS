"""One MCP stdio session for a short sequence of calls (observe, then act).

Desktop actions must re-read a window and act on the element tokens of that
same read, so both calls share one server process. Every call is checked
against two fixed allowlists: `read_tools` must also declare `readOnlyHint`,
`action_tools` are the only tools that may change anything. Server stderr is
discarded and no Jarvis environment variables are inherited.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from jarvis_core.mcp_client.client import (
    McpCallError,
    _contains_cancelled,
    _find_call_error,
    _open_discard,
)
from jarvis_core.mcp_client.config import McpServerConfig
from jarvis_core.tools.base import ToolError

CallFn = Callable[..., Awaitable[str]]


def _find_tool_error(exc: BaseException) -> ToolError | None:
    """A ToolError raised by the caller inside the session, unwrapped."""
    if isinstance(exc, ToolError):
        return exc
    if isinstance(exc, BaseExceptionGroup):
        for inner in exc.exceptions:
            found = _find_tool_error(inner)
            if found is not None:
                return found
    return None


@asynccontextmanager
async def mcp_session(
    server: McpServerConfig,
    *,
    read_tools: frozenset[str],
    action_tools: frozenset[str],
) -> AsyncIterator[CallFn]:
    """Yield ``call(tool, arguments, *, structured=False) -> str``."""
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError as exc:
        raise McpCallError(
            f"El servidor MCP '{server.name}' requiere el extra mcp: uv sync --extra mcp"
        ) from exc
    if not server.command:
        raise McpCallError(f"El servidor MCP '{server.name}' no tiene un comando válido.")

    params = StdioServerParameters(
        command=server.command[0],
        args=list(server.command[1:]),
        env={**server.env, "PYTHON_DOTENV_DISABLED": "1"},
        cwd=server.cwd,
    )
    try:
        with _open_discard() as errlog:
            async with stdio_client(params, errlog=errlog) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await asyncio.wait_for(session.initialize(), server.timeout_seconds)
                    listed = await asyncio.wait_for(session.list_tools(), server.timeout_seconds)
                    read_only = {
                        t.name
                        for t in listed.tools
                        if t.annotations is not None and t.annotations.readOnlyHint is True
                    }
                    offered = {t.name for t in listed.tools}

                    async def call(
                        tool: str, arguments: dict[str, Any], *, structured: bool = False
                    ) -> str:
                        if tool in read_tools:
                            if tool not in read_only:
                                raise McpCallError(
                                    f"El servidor MCP '{server.name}' no declara "
                                    "la herramienta como de solo lectura."
                                )
                        elif tool not in action_tools:
                            raise McpCallError(
                                f"La herramienta no está permitida en el servidor MCP "
                                f"'{server.name}'."
                            )
                        if tool not in offered:
                            raise McpCallError(
                                f"El servidor MCP '{server.name}' no ofrece la "
                                "herramienta solicitada."
                            )
                        try:
                            result = await asyncio.wait_for(
                                session.call_tool(tool, arguments), server.timeout_seconds
                            )
                        except TimeoutError as exc:
                            raise McpCallError(
                                f"El servidor MCP '{server.name}' agotó el tiempo de espera."
                            ) from exc
                        texts = [
                            block.text
                            for block in result.content
                            if getattr(block, "type", None) == "text"
                            and isinstance(getattr(block, "text", None), str)
                        ]
                        if result.isError:
                            # The driver's own error text is useful (stale element,
                            # window gone) and carries no secrets of ours.
                            detail = " ".join(texts)[:300]
                            raise McpCallError(
                                f"El servidor MCP '{server.name}' devolvió un error: {detail}"
                            )
                        if structured and isinstance(result.structuredContent, dict):
                            return json.dumps(result.structuredContent, ensure_ascii=False)
                        return "\n".join(texts)

                    yield call
    except asyncio.CancelledError:
        raise
    except McpCallError:
        raise
    except BaseExceptionGroup as exc:
        if _contains_cancelled(exc):
            raise asyncio.CancelledError from None
        inner = _find_tool_error(exc) or _find_call_error(exc)
        if inner is not None:
            raise inner from None
        raise McpCallError(f"No se pudo comunicar con el servidor MCP '{server.name}'.") from exc
    except ToolError:
        raise
    except Exception as exc:
        raise McpCallError(f"No se pudo comunicar con el servidor MCP '{server.name}'.") from exc
