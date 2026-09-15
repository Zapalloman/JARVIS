#!/usr/bin/env python3
"""Live BrowserOS contract on localhost fixtures; never opens an owner account.

May auto-launch BrowserOS. Creates its own tabs; closes only those fixture tabs.
Uses the production dispatcher/actor, with no LLM or external messages/payments.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from jarvis_core.tools.base import ToolContext
from jarvis_core.tools.builtins.browser import (
    BrowserClickTool,
    BrowserExtractTool,
    BrowserOpenTool,
    BrowserSelectTool,
    BrowserSnapshotTool,
)
from jarvis_core.tools.builtins.browser.actor import get_actor
from jarvis_core.tools.builtins.browser import session
from jarvis_core.tools.dispatcher import ToolDispatcher


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        content = (
            '<h1>Fixture inbox</h1><a href="/message/1">Aurora update</a>'
            "<p>Preview only. Open the message to read its body.</p>"
            if self.path == "/inbox"
            else "<h1>Aurora update</h1><p>Full message: the synthetic launch code is forty-two.</p>"
            '<a href="/inbox">Back to inbox</a>'
        )
        body = (
            "<!doctype html><html><head><title>Jarvis synthetic browser test</title></head>"
            "<body>" + content + "</body></html>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: Any) -> None:
        pass


async def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    d = ToolDispatcher()
    for cls in (
        BrowserOpenTool,
        BrowserSnapshotTool,
        BrowserSelectTool,
        BrowserClickTool,
        BrowserExtractTool,
    ):
        d.register(cls())
    ctx = ToolContext(session_id="synthetic-browser-smoke")
    actor = get_actor(ctx.session_id)
    other_ctx = ToolContext(session_id="synthetic-browser-smoke-second")
    other = get_actor(other_ctx.session_id)
    metrics = {}
    try:
        cold = not await session._mcp_endpoint_up()
        actor.begin("Abre " + base + "/inbox")
        started = time.monotonic()
        await d.dispatch("browser_open", {"url": base + "/inbox"}, ctx)
        metrics["open_seconds"] = round(time.monotonic() - started, 3)
        assert actor.url == base + "/inbox"
        print("owned tab + observed URL: PASS", flush=True)
        actor.begin("¿Cuál es el último correo?")
        await d.dispatch("browser_snapshot", {}, ctx)
        match = [e for e in actor.refs.values() if "Aurora update" in e.label]
        assert len(match) == 1, "Expected a unique synthetic link"
        ref = f"v{actor.revision}:{match[0].ref}"
        await d.dispatch("browser_select", {"ref": ref}, ctx)
        assert actor.finish("Aurora update") == "Aurora update"
        actor.begin("ábrelo")
        started = time.monotonic()
        await d.dispatch("browser_click", {"ref": ref}, ctx)
        metrics["open_reference_seconds"] = round(time.monotonic() - started, 3)
        assert actor.url == base + "/message/1"
        assert actor.finish("Abierto") == "Abierto"
        actor.begin("léemelo en voz alta")
        result = await d.dispatch("browser_extract", {}, ctx)
        assert "forty-two" in result["content"]
        assert actor.finish("Full message") == "Full message"
        print("inspect → select → open it → read body: PASS", flush=True)
        other.begin("Abre " + base + "/inbox")
        await d.dispatch("browser_open", {"url": base + "/inbox"}, other_ctx)
        assert other.page != actor.page
        assert actor.url == base + "/message/1"
        print("second conversation has an independent tab: PASS", flush=True)
        # Drop/reopen MCP only; never kill the owner's browser to test recovery.
        await session.close_session()
        actor.begin("léemelo en voz alta")
        await d.dispatch("browser_snapshot", {}, ctx)
        assert actor.url == base + "/message/1"
        print("MCP reconnect retains the owned tab: PASS", flush=True)
        print(json.dumps({"cold_start": cold, **metrics}), flush=True)
    finally:
        # Use only the installed server's declared close tool/schema.
        if session.is_session_active():
            try:
                tools = await (await session.get_session()).session.list_tools()
                by_name = {tool.name: tool for tool in tools.tools}
                for page in (actor.page, other.page):
                    if page is None:
                        continue
                    pages = dict(await session._list_pages_pairs())
                    if not pages.get(page, "").startswith(base + "/"):
                        continue
                    if "close_page" in by_name:
                        await session.call_tool("close_page", {"page": page})
                    elif "tabs" in by_name:
                        schema = by_name["tabs"].inputSchema.get("properties", {})
                        if "close" in schema.get("action", {}).get("enum", []):
                            await session.call_tool(
                                "tabs", {"action": "close", "page": page}
                            )
            finally:
                await session.close_session()
        await asyncio.to_thread(server.shutdown)
        server.server_close()


if __name__ == "__main__":
    asyncio.run(main())
