"""Evaluate BrowserOS-MCP as a structured-snapshot browser backend (Paso 3).

Context: opening a *specific* list item in Gmail is slow with the current
Playwright backend because `browser_extract` returns plain text only — the model
must guess a CSS selector and each miss costs a 10s `browser_click` timeout
(handoff 2026-06-07). BrowserOS exposes `take_snapshot` / `take_enhanced_snapshot`
which return an *indexed, structured* view of clickable elements, so the model
can say "click element 3" instead of inventing CSS. This script checks whether
that actually fixes the "open and read the last message" task.

It does NOT touch Jarvis's tool dispatcher. It is a standalone harness (like
`bench_tool_models.py`) that talks to the BrowserOS MCP server over HTTP and
drives the real task with the production tool model (Moonshot Kimi).

PREREQUISITE (manual, GUI): run BrowserOS, log into Gmail, enable its MCP server
at chrome://browseros/mcp, and confirm the URL. Default is
http://127.0.0.1:9239/mcp (override with JARVIS_BROWSEROS_MCP_URL).

Modes:
  uv run python scripts/eval_browseros_mcp.py --snapshot
      Connect, list the MCP tools, and dump take_snapshot/take_enhanced_snapshot
      of the active page. No model. Use this first, right after logging in.

  uv run python scripts/eval_browseros_mcp.py
      Full eval: drive "open and read my latest Gmail message" with the model
      using the BrowserOS MCP tools; report per-round latency, rounds, and
      whether the task completed.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_dotenv() -> None:
    env_path = _REPO_ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip())


_load_dotenv()

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import streamablehttp_client  # noqa: E402

from jarvis_core.llm.base import ChatMessage, ToolCallRequest  # noqa: E402
from jarvis_core.llm.openai_compatible_provider import (  # noqa: E402
    OpenAICompatibleProvider,
)

# ── Config ───────────────────────────────────────────────────────────────
MCP_URL = os.environ.get("JARVIS_BROWSEROS_MCP_URL", "http://127.0.0.1:9239/mcp")
_MOONSHOT = ("https://api.moonshot.ai/v1", "MOONSHOT_API_KEY")
_MODEL = "kimi-k2.6"

# Curated subset of the 53 MCP tools relevant to the read-a-message task. We
# expose only these to the model so the snapshot (not tool sprawl) is the
# variable under test. Names per docs.browseros.com.
_TASK_TOOLS = {
    "get_active_page",
    "navigate_page",
    "take_snapshot",
    "take_enhanced_snapshot",
    "get_page_content",
    "click",
    "scroll",
}

_SYSTEM = (
    "Eres Jarvis, un mayordomo de IA, operando el navegador del usuario vía "
    "herramientas MCP. TODAS las tools requieren el argumento `page` (número de "
    "página). Para localizar elementos usa take_snapshot(page=N): te da los "
    "elementos clicables indexados como [id] con su etiqueta. Para abrir uno, "
    "click(page=N, ...) usando ese id. NO inventes selectores CSS. Tras abrir el "
    "mensaje, take_snapshot o get_page_content para leerlo. Responde en español, breve."
)
# Filled in at runtime with the detected Gmail page number.
_USER_TMPL = (
    "El Gmail del usuario ya está abierto e iniciado sesión en la página {page} "
    "(bandeja de entrada). Léeme el mensaje más reciente (el de más arriba de la "
    "lista): ábrelo y dime remitente y asunto."
)

_CALL_TIMEOUT_S = 90.0
_MAX_ROUNDS = 8


def _mcp_tool_to_openai(tool: Any) -> dict[str, Any]:
    """Convert an MCP Tool (name/description/inputSchema) to OpenAI tool schema."""
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": (tool.description or "")[:1024],
            "parameters": tool.inputSchema or {"type": "object", "properties": {}},
        },
    }


def _result_text(result: Any) -> str:
    """Flatten an MCP CallToolResult's content blocks into text."""
    parts: list[str] = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(text)
        else:
            parts.append(str(block))
    return "\n".join(parts) if parts else "(no content)"


async def _dump_snapshots(session: ClientSession) -> None:
    """List tools and dump snapshots of the active page (no model)."""
    listed = await session.list_tools()
    names = [t.name for t in listed.tools]
    print(f"\nMCP server exposes {len(names)} tools:")
    print("  " + ", ".join(names))
    missing = _TASK_TOOLS - set(names)
    if missing:
        print(f"\n⚠ expected task tools missing from server: {sorted(missing)}")

    for tool_name in ("get_active_page", "take_snapshot", "take_enhanced_snapshot"):
        if tool_name not in names:
            continue
        print(f"\n{'─' * 70}\n{tool_name}:\n{'─' * 70}")
        try:
            t0 = time.perf_counter()
            res = await asyncio.wait_for(session.call_tool(tool_name, {}), timeout=_CALL_TIMEOUT_S)
            dt = time.perf_counter() - t0
            text = _result_text(res)
            print(f"[{dt:.2f}s, {len(text)} chars]\n{text[:4000]}")
            if len(text) > 4000:
                print(f"... (+{len(text) - 4000} chars truncated)")
        except Exception as e:
            print(f"  ERROR: {e}")


async def _run_task(session: ClientSession) -> None:
    """Drive the real read-a-message task with the model over MCP tools."""
    api_key = os.environ.get(_MOONSHOT[1], "")
    if not api_key:
        print(f"missing {_MOONSHOT[1]} in env/.env — cannot run model task")
        return

    listed = await session.list_tools()
    available = {t.name: t for t in listed.tools}
    tools = [_mcp_tool_to_openai(t) for n, t in available.items() if n in _TASK_TOOLS]
    if not tools:
        print(f"none of the task tools {_TASK_TOOLS} are on the server; aborting")
        return

    # Find the Gmail page so the model can target it directly (the bottleneck we
    # test is reading a message, not navigation/login).
    pages_text = _result_text(await session.call_tool("list_pages", {}))
    gmail_page = 1
    for line in pages_text.splitlines():
        line = line.strip()
        if line[:2].rstrip(".").isdigit() and "Gmail" in line:
            gmail_page = int(line.split(".", 1)[0])
            break
    user = _USER_TMPL.format(page=gmail_page)
    print(
        f"Gmail detected on page {gmail_page}. Driving task with {len(tools)} tools: "
        f"{[t['function']['name'] for t in tools]}\n"
    )

    provider = OpenAICompatibleProvider(
        name="moonshot-kimi",
        base_url=_MOONSHOT[0],
        api_key=api_key,
        default_model=_MODEL,
    )
    messages: list[ChatMessage] = [
        ChatMessage(role="system", content=_SYSTEM),
        ChatMessage(role="user", content=user),
    ]
    total = 0.0
    try:
        for i in range(_MAX_ROUNDS):
            t0 = time.perf_counter()
            try:
                resp = await asyncio.wait_for(
                    provider.chat(messages, tools=tools, max_tokens=1024),
                    timeout=_CALL_TIMEOUT_S,
                )
            except Exception as e:
                print(f"  r{i + 1}: model error: {str(e)[:200]}")
                break
            dt = time.perf_counter() - t0
            total += dt
            tc = resp.tool_calls[0] if resp.tool_calls else None

            if tc is None:
                print(f"  r{i + 1}: {dt:5.1f}s  ·final  {(resp.content or '')[:300]}")
                print(f"\n✓ completed in {i + 1} rounds, {total:.1f}s")
                return

            print(f"  r{i + 1}: {dt:5.1f}s  →tool  {tc.name}({tc.arguments[:120]})")
            messages.append(
                ChatMessage(
                    role="assistant",
                    content=resp.content,
                    tool_calls=[ToolCallRequest(tc.id, tc.name, tc.arguments)],
                    reasoning_content=resp.reasoning,
                )
            )
            try:
                args = json.loads(tc.arguments) if tc.arguments.strip() else {}
            except json.JSONDecodeError:
                args = {}
            try:
                te0 = time.perf_counter()
                res = await asyncio.wait_for(
                    session.call_tool(tc.name, args), timeout=_CALL_TIMEOUT_S
                )
                tool_text = _result_text(res)
                tdt = time.perf_counter() - te0
                print(f"        ↳ {tdt:5.1f}s  {len(tool_text)} chars")
            except Exception as e:
                tool_text = f"error: {e}"
                print(f"        ↳ tool error: {str(e)[:160]}")
            # Cap the tool result fed back to the model (snapshots can be large).
            messages.append(ChatMessage(role="tool", content=tool_text[:12000], tool_call_id=tc.id))
        print(f"\n✗ did not finish within {_MAX_ROUNDS} rounds ({total:.1f}s)")
    finally:
        await provider.aclose()


async def main() -> None:
    snapshot_only = "--snapshot" in sys.argv[1:]
    print(f"Connecting to BrowserOS MCP at {MCP_URL} ...")
    try:
        async with (
            streamablehttp_client(MCP_URL) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            print("✓ connected + initialized")
            if snapshot_only:
                await _dump_snapshots(session)
            else:
                await _run_task(session)
    except Exception as e:
        print(f"\n✗ could not connect/run: {e}")
        print("  Is BrowserOS running with its MCP server enabled " "(chrome://browseros/mcp)?")
        print(f"  Expected URL: {MCP_URL} " "(override with JARVIS_BROWSEROS_MCP_URL)")


if __name__ == "__main__":
    asyncio.run(main())
