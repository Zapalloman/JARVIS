#!/usr/bin/env python3
"""ES/EN semantic acceptance with pinned local model and isolated encrypted SQL.

Only synthetic fixtures are used. --download fetches public model weights once;
normal runtime and this test otherwise use the local cache exclusively.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import tempfile
import sys
import time
from pathlib import Path

from jarvis_core.config import get_settings
from jarvis_core.memory.episodic import MODEL, REVISION, LocalHistoryEmbedder
from jarvis_core.runtime import build_memory

CORPUS = [
    "Decidimos usar SQLite para el inventario de la librería Aurora.",
    "La reunión del proyecto Faro será el martes a las diez.",
    "For the garden irrigation we chose a drip system with a timer.",
    "El presupuesto del viaje a Mendoza es de cuatrocientos dólares.",
    "Para la receta de pan hacen falta levadura y harina.",
    "The backup files are kept on the blue external hard drive.",
    "La aplicación de cocina se llamará Cuchara y tendrá recetas vegetarianas.",
    "We postponed the website launch until Friday because the checkout is broken.",
]
CASES = [
    ("¿Qué base de datos elegimos para gestionar los libros de Aurora?", 0),
    ("¿Cuándo nos juntamos por Faro?", 1),
    ("How are we going to water the garden?", 2),
    ("¿Cómo vamos a regar el jardín?", 2),
    ("What database did we pick for Aurora?", 0),
    ("¿Cuánto dinero teníamos para ir a Mendoza?", 3),
    ("What is the budget for the Mendoza trip?", 3),
    ("¿Dónde guardamos los archivos de respaldo?", 5),
    ("Where are the backups stored?", 5),
    ("¿Qué ingredientes usamos para hacer pan?", 4),
    ("What ingredients do we need to bake bread?", 4),
    ("¿Cómo se llama nuestra aplicación de recetas?", 6),
    ("What is the name of our cooking application?", 6),
    ("Why was the website release delayed?", 7),
    ("¿Por qué aplazamos el lanzamiento del sitio web?", 7),
    ("Para el inventario de Aurora, ¿qué motor habíamos elegido?", 0),
    ("¿Cuál es la temperatura del sol?", None),
    ("How tall is Mount Everest?", None),
    ("¿Quién ganó el campeonato de fútbol?", None),
    ("How do I change a bicycle tire?", None),
    ("¿Cuántos planetas tiene el sistema solar?", None),
]


def evaluate() -> dict:
    embedder = LocalHistoryEmbedder()
    corpus = embedder.encode(CORPUS)
    queries = embedder.encode([q for q, _ in CASES])
    results = []
    for i, ((_, expected), query) in enumerate(zip(CASES, queries, strict=True)):
        scores = [sum(a * b for a, b in zip(query, doc, strict=True)) for doc in corpus]
        best = max(range(len(scores)), key=scores.__getitem__)
        actual = best if scores[best] >= 0.45 else None
        results.append(
            {
                "case": i,
                "expected": expected,
                "actual": actual,
                "similarity": round(scores[best], 4),
                "pass": expected == actual,
            }
        )
    return {
        "model": MODEL,
        "revision": REVISION,
        "threshold": 0.45,
        "cases": results,
        "passed": sum(r["pass"] for r in results),
        "total": len(results),
    }


async def lifecycle(llm: bool = False) -> None:
    with tempfile.TemporaryDirectory(prefix="jarvis-history-smoke-") as directory:
        root = Path(directory)
        settings = get_settings().model_copy(
            update={
                "data_dir": root,
                "database_url": f"sqlite+aiosqlite:///{root}/test.db",
                "lancedb_path": root / "vectors",
                "history_recall_enabled": True,
            }
        )
        assert settings.resolved_database_url() == f"sqlite+aiosqlite:///{root}/test.db"
        assert settings.resolved_lancedb_path().is_relative_to(root)
        memory, close = await build_memory(settings, "synthetic-history-smoke-key")
        try:
            session = await memory.start_session()
            for text in CORPUS:
                await memory.add_turn(session_id=session.id, role="user", content=text)
            for _ in range(300):
                if memory.episodic.ready:
                    break
                await asyncio.sleep(0.1)
            assert memory.episodic.ready, memory.episodic.status
            print("encrypted backup + initial indexing: PASS", flush=True)
            await close
            memory, close = await build_memory(settings, "synthetic-history-smoke-key")
            for _ in range(300):
                if memory.episodic.ready:
                    break
                await asyncio.sleep(0.1)
            assert memory.episodic.ready, memory.episodic.status
            for query, expected in CASES:
                started = time.monotonic()
                hits = await memory.recall(query, k=1)
                if expected is None:
                    assert not hits
                else:
                    assert hits and hits[0].text == CORPUS[expected], (query, hits)
                assert time.monotonic() - started < 0.8
            context = await memory.history_context(CASES[0][0], set())
            assert "SQLite" in context and "turn_id" in context
            assert not await memory.preferences.list(session.id)
            print(
                "reopen + bilingual recall + distractor rejection + provenance: PASS",
                flush=True,
            )
        finally:
            await close
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            str(Path(__file__).resolve()),
            "--reopen",
            str(root),
            *(["--llm"] if llm else []),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=90)
        except BaseException:
            process.kill()
            await process.wait()
            raise
        assert process.returncode == 0, stderr.decode()
        print(stdout.decode().strip(), flush=True)


async def reopen(root: Path, llm: bool) -> None:
    if not root.name.startswith("jarvis-history-smoke-"):
        raise ValueError("Only a synthetic smoke directory can be reopened")
    settings = get_settings().model_copy(
        update={
            "data_dir": root,
            "database_url": f"sqlite+aiosqlite:///{root}/test.db",
            "lancedb_path": root / "vectors",
            "history_recall_enabled": True,
        }
    )
    memory, close = await build_memory(settings, "synthetic-history-smoke-key")
    try:
        for _ in range(300):
            if memory.episodic.ready:
                break
            await asyncio.sleep(0.1)
        assert memory.episodic.ready
        context = await memory.history_context(CASES[0][0], set())
        assert "SQLite" in context
        print("separate Python process + automatic history: PASS", flush=True)
        if llm:
            from jarvis_core.cli import _build_env, _resolve_config
            from jarvis_core.llm.registry import load_registry
            from jarvis_core.orchestrator import Orchestrator
            from jarvis_core.router.loader import load_router_config
            from jarvis_core.router.router import Router
            from jarvis_core.runtime import make_classifier
            from jarvis_core.tools.dispatcher import ToolDispatcher

            matrix = load_router_config(
                _resolve_config(
                    None, "config/router.yaml", "config/router.example.yaml"
                )
            )
            registry = load_registry(
                _resolve_config(
                    None, "config/providers.yaml", "config/providers.example.yaml"
                ),
                env=_build_env(),
            )

            def local_provider(name):
                if name not in matrix.providers or not matrix.providers[name].is_local:
                    raise RuntimeError("Smoke permits local inference only")
                return registry.get(name)

            orch = Orchestrator(
                memory=memory,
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
            try:
                reply = await orch.process_text(
                    "Para el inventario de Aurora, ¿qué motor habíamos elegido?"
                )
                assert "sqlite" in reply.immediate.lower(), (
                    "Local LLM failed historical context reuse"
                )
                print(
                    "local LLM answer using historical context in a new session: PASS",
                    flush=True,
                )
            finally:
                await orch.aclose()
                await registry.aclose()
    finally:
        await close


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--llm", action="store_true")
    parser.add_argument("--reopen", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.reopen:
        asyncio.run(reopen(args.reopen, args.llm))
        return
    if args.download:
        from sentence_transformers import SentenceTransformer

        SentenceTransformer(MODEL, revision=REVISION, device="cpu")
    report = evaluate()
    print(json.dumps(report, indent=2), flush=True)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    assert report["passed"] == report["total"], "Semantic acceptance failed"
    asyncio.run(lifecycle(args.llm))


if __name__ == "__main__":
    main()
