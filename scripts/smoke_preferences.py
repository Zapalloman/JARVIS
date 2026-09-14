#!/usr/bin/env python3
"""Exercise real local inference with synthetic preferences in a temporary DB.

Run with apps/core/.venv/bin/python scripts/smoke_preferences.py. Never opens the
owner's database, invokes general tools, or permits a cloud provider. No secrets
or real preference contents are printed. Requires the configured local LLM.
"""

from __future__ import annotations

import asyncio
import tempfile
import time
from pathlib import Path

from jarvis_core.cli import _build_env, _resolve_config
from jarvis_core.config import get_settings
from jarvis_core.llm.base import LLMProvider
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.llm.registry import load_registry
from jarvis_core.orchestrator import Orchestrator
from jarvis_core.router.loader import load_router_config
from jarvis_core.router.router import Router
from jarvis_core.runtime import build_memory, make_classifier
from jarvis_core.tools.dispatcher import ToolDispatcher


async def main() -> None:
    matrix = load_router_config(
        _resolve_config(None, "config/router.yaml", "config/router.example.yaml")
    )
    registry = load_registry(
        _resolve_config(None, "config/providers.yaml", "config/providers.example.yaml"),
        env=_build_env(),
    )

    def local_provider(name: str) -> LLMProvider:
        if name not in matrix.providers or not matrix.providers[name].is_local:
            raise RuntimeError("This smoke test permits local inference only")
        return registry.get(name)

    try:
        with tempfile.TemporaryDirectory(prefix="jarvis-memory-smoke-") as temp:
            settings = get_settings().model_copy(
                update={
                    "data_dir": Path(temp),
                    "database_url": f"sqlite+aiosqlite:///{temp}/test.db",
                    "lancedb_path": Path(temp) / "vectors",
                }
            )
            key = "synthetic-smoke-key-not-an-owner-secret-20260905"
            memory, close = await build_memory(settings, key)

            def make_orchestrator(manager: MemoryManager) -> Orchestrator:
                orch = Orchestrator(
                    memory=manager,
                    router=Router(
                        get_provider=local_provider,
                        classifier=make_classifier(matrix, registry),
                        matrix=matrix,
                        strict_local_for_personal=True,
                    ),
                    dispatcher=ToolDispatcher(),
                    prefetch_providers=False,
                )
                orch._browser_intent_detector = None
                return orch

            orch = make_orchestrator(memory)
            try:
                started = time.monotonic()
                result = await orch.process_text(
                    "Recuerda que prefiero respuestas breves"
                )
                assert result.immediate.startswith("Recordado:"), result.immediate
                print(f"remember: PASS ({time.monotonic() - started:.2f}s)", flush=True)
                await orch.aclose()
                await close
                # A new runtime/SQL connection and a new conversational session.
                memory, close = await build_memory(settings, key)
                orch = make_orchestrator(memory)
                inspection = await orch.process_text(
                    "¿Qué recuerdas de mis preferencias?"
                )
                assert "breves" in inspection.immediate
                print("reopen + inspect: PASS", flush=True)
                started = time.monotonic()
                answer = await orch.process_text(
                    "¿Cómo prefiero que sean tus respuestas?"
                )
                assert any(
                    word in answer.immediate.lower()
                    for word in ("breve", "concisa", "corta")
                ), answer.immediate
                print(
                    f"automatic recall: PASS ({time.monotonic() - started:.2f}s)",
                    flush=True,
                )
                started = time.monotonic()
                updated = await orch.process_text(
                    "Ahora prefiero respuestas detalladas"
                )
                active = await memory.preferences.list(updated.session_id)
                assert len(active) == 1 and active[0].version == 2, updated.immediate
                assert (
                    "detalladas" in active[0].value and "breves" not in active[0].value
                )
                print(
                    f"correction: PASS ({time.monotonic() - started:.2f}s)", flush=True
                )
                started = time.monotonic()
                forgotten = await orch.process_text(
                    "Olvida mi preferencia sobre la longitud"
                )
                assert forgotten.immediate.startswith("Olvidado:"), forgotten.immediate
                assert await memory.preferences.list("new-session") == []
                print(f"forget: PASS ({time.monotonic() - started:.2f}s)", flush=True)
            finally:
                await orch.aclose()
                await close
    finally:
        await registry.aclose()


if __name__ == "__main__":
    asyncio.run(main())
