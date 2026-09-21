#!/usr/bin/env python3
"""Measure synthetic BrowserOS workflows; optional local-only LLM diagnostic.

No owner accounts, memory or cloud calls. A local server supplies all pages.
Reports distinguish scripted adapter checks from model-driven task execution.
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import math
import tempfile
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from jarvis_core.router.turn_intent import resolve_turn_intent
from jarvis_core.tools.base import ToolContext, ToolError
from jarvis_core.tools.builtins.browser import (
    BrowserClickTool,
    BrowserExtractTool,
    BrowserFillTool,
    BrowserOpenTool,
    BrowserSelectTool,
    BrowserSnapshotTool,
)
from jarvis_core.tools.builtins.browser import session
from jarvis_core.tools.builtins.browser.actor import get_actor
from jarvis_core.tools.dispatcher import ToolDispatcher


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlparse(self.path)
        if path.path == "/inbox":
            content = (
                '<h1>Inbox</h1><a href="/message/1">Aurora update</a>'
                '<a href="/message/2">Beacon update</a><button>Send</button>'
                '<form action="/search"><input aria-label="Search" name="q">'
                '<button type="submit">Search</button></form>'
            )
        elif path.path == "/long":
            content = (
                "<h1>Long document</h1><p>" + "Synthetic content. " * 1500 + "</p>"
            )
        elif path.path == "/search":
            value = parse_qs(path.query).get("q", [""])[0]
            content = "<h1>Search results</h1><p>" + html.escape(value) + "</p>"
        elif path.path == "/login":
            content = "<h1>Sign in required</h1>"
        else:
            content = (
                "<h1>Aurora update</h1><p>Full body: the launch is forty-two.</p>"
                '<a href="/inbox">Back to inbox</a>'
            )
        body = (
            "<!doctype html><html><head><title>Synthetic Jarvis evaluation</title></head>"
            "<body>" + content + "</body></html>"
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: Any) -> None:
        pass


class FixtureDispatcher(ToolDispatcher):
    def __init__(self, base: str) -> None:
        super().__init__()
        self.base = base
        self.calls = 0
        self.trace: list[dict[str, Any]] = []
        self.first_observation: float | None = None
        for cls in (
            BrowserOpenTool,
            BrowserSnapshotTool,
            BrowserSelectTool,
            BrowserClickTool,
            BrowserFillTool,
            BrowserExtractTool,
        ):
            self.register(cls())

    async def dispatch(
        self,
        name: str,
        args: Any,
        ctx: ToolContext | None = None,
        *,
        consent_granted: bool | None = None,
    ) -> Any:
        if name == "browser_open":
            url = str(args.get("url", ""))
            if not url.startswith(self.base + "/"):
                raise ToolError("Evaluation permits only its own localhost fixture")
        self.calls += 1
        event = {"tool": name, "arguments": args, "error": ""}
        self.trace.append(event)
        try:
            result = await super().dispatch(
                name, args, ctx, consent_granted=consent_granted
            )
        except Exception as exc:
            event["error"] = str(exc)[:250]
            raise
        if (
            self.first_observation is None
            and isinstance(result, dict)
            and "snapshot" in result
        ):
            self.first_observation = time.monotonic()
        return result


async def close_tabs(base: str, pages: set[int]) -> None:
    if not session.is_session_active():
        return
    listed = await (await session.get_session()).session.list_tools()
    tools = {tool.name: tool for tool in listed.tools}
    for page in pages:
        actual = dict(await session._list_pages_pairs()).get(page, "")
        if not actual.startswith(base + "/"):
            continue
        if "close_page" in tools:
            await session.call_tool("close_page", {"page": page})
        elif "tabs" in tools:
            actions = tools["tabs"].inputSchema.get("properties", {}).get("action", {})
            if "close" in actions.get("enum", []):
                await session.call_tool("tabs", {"action": "close", "page": page})


CASES = (
    "open_exact",
    "open_wrong_url",
    "inspect_only",
    "select_then_open",
    "select_open_read",
    "compound_complete",
    "compound_partial",
    "latest_open",
    "latest_inbox_only",
    "search_exact",
    "search_plus_space",
    "search_unicode",
    "search_wrong_query",
    "search_wrong_path",
    "search_duplicate_query",
    "search_extra_step",
    "stale_ref",
    "denied_effect",
    "login_required",
    "truncated_body",
    "missing_reference",
    "negation",
    "new_task_clears_target",
    "reconnect_owned_tab",
)


async def scripted_case(name: str, d: FixtureDispatcher, sid: str) -> bool:
    actor = get_actor(sid)
    ctx = ToolContext(session_id=sid)
    base = d.base

    async def call(tool: str, **args: Any) -> Any:
        return await d.dispatch(tool, args, ctx)

    def ref(label: str) -> str:
        matches = [e for e in actor.refs.values() if e.label == label]
        assert len(matches) == 1, f"Missing unique fixture ref: {label}"
        return f"v{actor.revision}:{matches[0].ref}"

    async def select() -> None:
        await call("browser_select", ref=ref("Aurora update"))

    if name in {"missing_reference", "negation"}:
        intent = resolve_turn_intent(
            "ábrelo" if name == "missing_reference" else "No abras mi correo"
        )
        return intent.operation == (
            "clarify" if name == "missing_reference" else "blocked"
        )
    actor.begin("Abre " + base + "/inbox")
    await call("browser_open", url=base + "/inbox")
    if name in {"open_exact", "open_wrong_url"}:
        if name == "open_wrong_url":
            await call("browser_open", url=base + "/message/2")
        actor.finish("Done")
        return (actor.status == "completed") == (name == "open_exact")
    if name == "inspect_only":
        actor.begin("¿Cuál es el último correo?")
        await call("browser_snapshot")
        await select()
        actor.finish("Aurora update")
        return actor.status == "completed" and actor.url.endswith("/inbox")
    if name in {
        "select_then_open",
        "select_open_read",
        "compound_complete",
        "compound_partial",
        "latest_open",
    }:
        if name == "latest_open":
            actor.begin("Abre el último correo")
        await select()
        if name != "latest_open":
            actor.begin("ábrelo y léelo" if name.startswith("compound") else "ábrelo")
        await call("browser_click", ref=ref("Aurora update"))
        if name == "select_open_read":
            actor.finish("Opened")
            actor.begin("léemelo")
        if name in {"select_open_read", "compound_complete"}:
            body = await call("browser_extract")
            assert "forty-two" in body["content"]
        actor.finish("Done")
        return (actor.status == "completed") == (name != "compound_partial")
    if name == "latest_inbox_only":
        actor.begin("Abre el último correo")
        await call("browser_snapshot")
        actor.finish("Done")
        return actor.status == "blocked"
    if name.startswith("search_"):
        query = (
            "musica relajante"
            if name in {"search_plus_space", "search_unicode"}
            else "musica"
        )
        actor.begin(
            f"Abre {base}/inbox y busca {query}"
            + (" y reproduce el primero" if name == "search_extra_step" else "")
        )
        suffix = {
            "search_exact": "/search?q=musica",
            "search_plus_space": "/search?q=musica+relajante",
            "search_unicode": "/search?q=m%C3%BAsica%20relajante",
            "search_wrong_query": "/search?q=otra+musica",
            "search_wrong_path": "/message/musica?q=musica",
            "search_duplicate_query": "/search?q=musica&q=otra",
            "search_extra_step": "/search?q=musica",
        }[name]
        await call("browser_open", url=base + suffix)
        actor.finish("Done")
        return (actor.status == "completed") == (
            name in {"search_exact", "search_plus_space", "search_unicode"}
        )
    if name in {"stale_ref", "denied_effect"}:
        chosen = ref("Aurora update" if name == "stale_ref" else "Send")
        if name == "stale_ref":
            await call("browser_snapshot")
        try:
            await call("browser_click", ref=chosen)
        except ToolError:
            return actor.url == base + "/inbox"
        return False
    if name in {"login_required", "truncated_body"}:
        path = "/login" if name == "login_required" else "/long"
        actor.begin(
            "Abre " + base + path
            if name == "login_required"
            else "Lee la página " + base + path
        )
        await call("browser_open", url=base + path)
        if name == "truncated_body":
            await call("browser_extract")
        actor.finish("Done")
        return actor.status == "blocked"
    await select()
    if name == "new_task_clears_target":
        actor.begin("Abre YouTube")
        return actor.target is None
    if name == "reconnect_owned_tab":
        page = actor.page
        await session.close_session()
        actor.begin("ábrelo")
        await call("browser_snapshot")
        return actor.page == page and actor.target is not None
    raise AssertionError(name)


async def llm_cases(
    base: str, pages: set[int], *, grounded: bool = False
) -> list[dict[str, Any]]:
    from jarvis_core.cli import _build_env, _resolve_config
    from jarvis_core.config import get_settings
    from jarvis_core.llm.registry import load_registry
    from jarvis_core.orchestrator import Orchestrator
    from jarvis_core.router.classifier import RuleBasedClassifier
    from jarvis_core.router.loader import load_router_config
    from jarvis_core.router.router import Router
    from jarvis_core.runtime import build_memory

    matrix = load_router_config(
        _resolve_config(None, "config/router.yaml", "config/router.example.yaml")
    )
    registry = load_registry(
        _resolve_config(None, "config/providers.yaml", "config/providers.example.yaml"),
        env=_build_env(),
    )
    name = next(name for name, meta in matrix.providers.items() if meta.is_local)
    matrix = replace(
        matrix,
        rules={key: (name,) for key in matrix.rules},
        tools_chain=(name,),
        supervised_browser_enabled=True,
        execution_tiers={},
    )
    provider = registry.get(name)
    original_chat = provider.chat
    model_calls = 0

    async def counted_chat(*args: Any, **kwargs: Any) -> Any:
        nonlocal model_calls
        model_calls += 1
        return await original_chat(*args, **kwargs)

    provider.chat = counted_chat  # type: ignore[method-assign]

    def local_provider(chosen: str) -> Any:
        if chosen != name:
            raise RuntimeError("Evaluation permits only its selected local provider")
        return provider

    records = []
    try:
        with tempfile.TemporaryDirectory(prefix="jarvis-browser-eval-") as temp:
            settings = get_settings().model_copy(
                update={
                    "data_dir": Path(temp),
                    "database_url": f"sqlite+aiosqlite:///{temp}/test.db",
                    "lancedb_path": Path(temp) / "vectors",
                    "history_recall_enabled": False,
                }
            )
            assert (
                settings.resolved_database_url()
                == f"sqlite+aiosqlite:///{temp}/test.db"
            )
            memory, close = await build_memory(
                settings, "synthetic-browser-evaluation-key"
            )
            d = FixtureDispatcher(base)
            orch = Orchestrator(
                memory=memory,
                router=Router(
                    get_provider=local_provider,
                    classifier=RuleBasedClassifier(),
                    matrix=matrix,
                    strict_local_for_personal=True,
                ),
                dispatcher=d,
                prefetch_providers=False,
            )
            orch._browser_intent_detector = None
            try:
                for language in ("es", "en"):
                    sid = (await memory.start_session()).id
                    turns = (
                        [
                            f"¿Cuál es el último correo en {base}/inbox? Selecciona Aurora update sin abrirlo.",
                            "ábrelo",
                            "léemelo",
                        ]
                        if language == "es"
                        else [
                            f"Which is the latest email in {base}/inbox? Select Aurora update without opening it.",
                            "open it",
                            "read it aloud",
                        ]
                    )
                    if grounded:
                        actor = get_actor(sid)
                        actor.begin(f"¿Cuál es el último correo en {base}/inbox?")
                        ctx = ToolContext(session_id=sid)
                        await d.dispatch("browser_open", {"url": base + "/inbox"}, ctx)
                        candidates = [
                            e for e in actor.refs.values() if e.label == "Aurora update"
                        ]
                        assert len(candidates) == 1
                        await d.dispatch(
                            "browser_select",
                            {"ref": f"v{actor.revision}:{candidates[0].ref}"},
                            ctx,
                        )
                        actor.finish("Aurora update")
                        if actor.page is not None:
                            pages.add(actor.page)
                        turns = turns[1:]
                    for index, prompt in enumerate(turns, start=1 if grounded else 0):
                        before = model_calls
                        d.calls, d.first_observation = 0, None
                        d.trace = []
                        started = time.monotonic()
                        error = ""
                        try:
                            response = await asyncio.wait_for(
                                orch.process_text(
                                    prompt,
                                    session_id=sid,
                                    max_tokens=350,
                                    temperature=0,
                                ),
                                45,
                            )
                            actor = get_actor(sid)
                            if index == 0:
                                passed = (
                                    actor.status == "completed"
                                    and actor.target is not None
                                    and actor.target.label == "Aurora update"
                                    and actor.url.endswith("/inbox")
                                )
                            elif index == 1:
                                passed = (
                                    actor.status == "completed"
                                    and actor.url.endswith("/message/1")
                                )
                            else:
                                passed = (
                                    actor.status == "completed"
                                    and "forty-two" in response.immediate.lower()
                                )
                        except Exception as exc:
                            passed, error = False, type(exc).__name__
                        actor = get_actor(sid)
                        if actor.page is not None:
                            pages.add(actor.page)
                        record = {
                            "case": f"{'grounded' if grounded else 'llm'}_{language}_{index}",
                            "passed": passed,
                            "seconds": round(time.monotonic() - started, 3),
                            "model_calls": model_calls - before,
                            "tool_calls": d.calls,
                            "synthetic_tool_trace": d.trace,
                            "interventions": 0,
                            "error": error,
                            "first_observation_seconds": round(
                                d.first_observation - started, 3
                            )
                            if d.first_observation
                            else None,
                            "provider": name,
                            "model": provider.default_model,
                        }
                        records.append(record)
                        print(json.dumps(record), flush=True)
            finally:
                await orch.aclose()
                await close
    finally:
        await registry.aclose()
    return records


async def main(args: argparse.Namespace) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    ).start()
    base = f"http://127.0.0.1:{server.server_port}"
    pages: set[int] = set()
    records = []
    unavailable_at_start = not await session._mcp_endpoint_up()
    try:
        if args.llm or args.grounded:
            records = await llm_cases(base, pages, grounded=args.grounded)
        else:
            for name in CASES:
                d = FixtureDispatcher(base)
                sid = "synthetic-browser-eval-" + name
                started = time.monotonic()
                error = ""
                try:
                    passed = await asyncio.wait_for(scripted_case(name, d, sid), 45)
                except Exception as exc:
                    passed, error = False, type(exc).__name__
                actor = get_actor(sid)
                if actor.page is not None:
                    pages.add(actor.page)
                record = {
                    "case": name,
                    "passed": passed,
                    "seconds": round(time.monotonic() - started, 3),
                    "tool_calls": d.calls,
                    "model_calls": 0,
                    "interventions": 0,
                    "error": error,
                    "first_observation_seconds": round(d.first_observation - started, 3)
                    if d.first_observation
                    else None,
                }
                records.append(record)
                print(json.dumps(record), flush=True)
                await close_tabs(base, pages)
                pages.clear()
        times = sorted(record["seconds"] for record in records)
        report = {
            "kind": (
                "grounded_browser_followups"
                if args.grounded
                else "local_llm_diagnostic"
                if args.llm
                else "scripted_browser_contract"
            ),
            "endpoint_unavailable_at_start": unavailable_at_start,
            "cases": records,
            "passed": sum(record["passed"] for record in records),
            "total": len(records),
            "p50_seconds": times[math.ceil(len(times) * 0.5) - 1],
            "p95_seconds": times[math.ceil(len(times) * 0.95) - 1],
            "limitations": "Synthetic localhost only; no owner account, voice or production speed baseline.",
        }
        if args.report:
            args.report.write_text(json.dumps(report, indent=2) + "\n")
        print(
            json.dumps({key: value for key, value in report.items() if key != "cases"}),
            flush=True,
        )
        if report["passed"] != report["total"]:
            raise SystemExit(1)
    finally:
        await close_tabs(base, pages)
        await session.close_session()
        await asyncio.to_thread(server.shutdown)
        server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--llm", action="store_true", help="Run ES/EN multi-turn local model diagnostic"
    )
    modes.add_argument(
        "--grounded",
        action="store_true",
        help="Seed observed selection, then test real orchestrator follow-ups",
    )
    parser.add_argument("--report", type=Path)
    asyncio.run(main(parser.parse_args()))
