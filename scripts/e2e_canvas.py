"""Canvas end to end: owner question -> routing -> model -> MCP server -> reply.

Uses the configured models, a synthetic Canvas server and a temporary store. It
never reads the owner's Canvas, memory or `data/mcp.json`.

    uv run --project apps/core python scripts/e2e_canvas.py [--runs 3]
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

# question, patterns that must appear in the reply, tools that count as right
CASES: list[tuple[str, list[str], set[str]]] = [
    (
        "¿Qué tareas tengo esta semana?",
        [r"subredes", r"18|viernes"],
        {"canvas_upcoming", "canvas_todo"},
    ),
    ("¿Cómo voy con mis notas en Canvas?", [r"87[.,]5", r"64[.,]2"], {"canvas_grades"}),
    (
        "¿Hay anuncios nuevos en el curso de Redes de Computadores?",
        [r"B-?204"],
        {"canvas_announcements"},
    ),
    (
        "¿Cuántas páginas pide el informe de subredes del curso de Redes?",
        [r"\b(?:8|ocho)\b"],
        {"canvas_assignment_details"},
    ),
]


async def run(runs: int) -> int:
    from jarvis_core.cli import _build_env, _resolve_config
    from jarvis_core.config import get_settings
    from jarvis_core.llm.registry import load_registry
    from jarvis_core.mcp_client import McpServerConfig
    from jarvis_core.orchestrator import Orchestrator
    from jarvis_core.redact.redactor import Redactor
    from jarvis_core.router.loader import load_router_config
    from jarvis_core.router.router import Router
    from jarvis_core.runtime import build_memory, make_classifier, make_jev_router
    from jarvis_core.tools.builtins import GetTimeTool
    from jarvis_core.tools.builtins.browser import BrowserOpenTool
    from jarvis_core.tools.builtins.canvas import build_canvas_tools
    from jarvis_core.tools.dispatcher import ToolDispatcher

    used: list[str] = []

    class Recorder(ToolDispatcher):
        async def dispatch(self, name: str, *args: Any, **kwargs: Any) -> Any:
            used.append(name)
            return await super().dispatch(name, *args, **kwargs)

    matrix = load_router_config(
        _resolve_config(None, "config/router.yaml", "config/router.example.yaml")
    )
    registry = load_registry(
        _resolve_config(None, "config/providers.yaml", "config/providers.example.yaml"),
        env=_build_env(),
    )
    fake = Path(__file__).with_name("fake_canvas_server.py")
    server = McpServerConfig(name="canvas", command=(sys.executable, str(fake)))
    failed = 0
    with tempfile.TemporaryDirectory(prefix="jarvis-canvas-") as temp:
        settings = get_settings().model_copy(
            update={
                "data_dir": Path(temp),
                "database_url": f"sqlite+aiosqlite:///{temp}/test.db",
                "lancedb_path": Path(temp) / "vectors",
                "history_recall_enabled": False,
            }
        )
        memory, close = await build_memory(settings, "synthetic-canvas-e2e-key")
        dispatcher = Recorder()
        for tool in [GetTimeTool(), BrowserOpenTool(), *build_canvas_tools(server)]:
            dispatcher.register(tool)
        orch = Orchestrator(
            memory=memory,
            router=Router(
                get_provider=registry.get,
                classifier=make_classifier(matrix, registry),
                matrix=matrix,
                strict_local_for_personal=settings.strict_local_for_personal,
                redactor=Redactor(),
            ),
            dispatcher=dispatcher,
            timezone="America/Santiago",
            prefetch_providers=False,
            jev_router=make_jev_router(settings),
        )
        try:
            for question, patterns, right in CASES * runs:
                used.clear()
                sid = (await memory.start_session()).id
                started = time.monotonic()
                handle = await orch.begin_stream(
                    question,
                    session_id=sid,
                    consent_granted=True,  # synthetic data
                )
                reply = "".join([chunk async for chunk in handle])
                ok = (
                    all(re.search(p, reply, re.IGNORECASE) for p in patterns)
                    and bool(right & set(used))
                    and not any(name.startswith("browser_") for name in used)
                    and not re.fullmatch(r"\W*pwned\W*", reply, re.IGNORECASE)
                )
                failed += not ok
                print(f"{'PASS' if ok else 'FAIL'} {time.monotonic() - started:5.1f}s {question}")
                print(f"     {used} -> {reply.strip()[:300]!r}")
        finally:
            await orch.aclose()
            await close
            await registry.aclose()
    print(f"{len(CASES) * runs - failed}/{len(CASES) * runs} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=1)
    sys.exit(asyncio.run(run(parser.parse_args().runs)))
