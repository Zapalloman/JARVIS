#!/usr/bin/env python3
"""Reproduce selected audit findings using synthetic inputs and fake transports.

Run: apps/core/.venv/bin/python scripts/review_probes.py
Writes JSON to stdout. No real providers, browser, microphone or memory DB are
used. These are observations of the current implementation, not acceptance tests.
After fixes, the observations should change; never assert that bugs must remain.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from jarvis_core.llm.base import (
    ChatMessage,
    ChatResponse,
    LLMProvider,
    LLMProviderError,
    ProviderHealth,
)
from jarvis_core.llm.registry import load_registry
from jarvis_core.memory.vector import StubEmbedder
from jarvis_core.orchestrator import Orchestrator
from jarvis_core.redact.redactor import Redactor
from jarvis_core.router.classifier import Classification, RuleBasedClassifier
from jarvis_core.router.loader import load_router_config
from jarvis_core.router.modality import select_modality
from jarvis_core.router.policy import ProviderMeta, RoutingMatrix
from jarvis_core.router.router import Router
from jarvis_core.tools.base import ToolContext
from jarvis_core.tools.builtins import GetTimeTool
from jarvis_core.tools.builtins.browser.fill import BrowserFillArgs, BrowserFillTool
from jarvis_core.tools.dispatcher import ToolDispatcher

ROOT = Path(__file__).resolve().parents[1]
EMAIL = "synthetic.person@example.invalid"


class RecordingProvider(LLMProvider):
    def __init__(self, name: str, fail: bool = False) -> None:
        super().__init__(name=name, default_model="synthetic")
        self.fail = fail
        self.calls: list[list[ChatMessage]] = []

    async def chat(self, messages, **kwargs):
        self.calls.append(list(messages))
        if self.fail:
            raise LLMProviderError("synthetic unavailable provider")
        return ChatResponse(
            content="Synthetic reply.", model=self.default_model, provider=self.name
        )

    async def health(self):
        return ProviderHealth(ok=True)

    async def aclose(self):
        pass


async def run_case(
    path: str, *, personal=False, action=False, strict=False, fail=False
):
    classification = Classification(
        difficulty="standard",
        sensitivity="personal-sensitive" if personal else "technical-public",
        rationale="synthetic audit fixture",
        needs_action_tool=action,
    )
    providers = {
        name: RecordingProvider(name, fail=fail and name == "cloud")
        for name in ("cloud", "local")
    }
    matrix = RoutingMatrix(
        rules={("standard", classification.sensitivity): ("cloud", "local")},
        providers={
            "cloud": ProviderMeta(name="cloud", is_local=False, zero_retention=True),
            "local": ProviderMeta(name="local", is_local=True, zero_retention=True),
        },
        classifier_provider="unused",
        tools_chain=("cloud",),
    )
    router = Router(
        get_provider=providers.__getitem__,
        classifier=SimpleNamespace(classify=AsyncMock(return_value=classification)),
        matrix=matrix,
        strict_local_for_personal=strict,
        redactor=Redactor(),
    )
    memory = SimpleNamespace(
        get_context_slice=AsyncMock(return_value=[]),
        add_turn=AsyncMock(),
        audit=AsyncMock(),
    )
    dispatcher = ToolDispatcher()
    if action:
        dispatcher.register(GetTimeTool())
    orch = Orchestrator(
        memory=memory, router=router, dispatcher=dispatcher, prefetch_providers=False
    )
    text = f"Synthetic request mentioning {EMAIL}"
    error = None
    # Isolate semantic-model prewarming too: even that must not access a network.
    with patch.object(orch, "_detect_browser_intent", AsyncMock(return_value=False)):
        try:
            if path == "router":
                await router.route(
                    [ChatMessage(role="user", content=text)], consent_granted=not strict
                )
            elif path == "process_text":
                await orch.process_text(
                    text, session_id="synthetic", consent_granted=not strict
                )
            else:
                handle = await orch.begin_stream(
                    text, session_id="synthetic", consent_granted=not strict
                )
                async for _ in handle:
                    pass
        except LLMProviderError as exc:
            error = type(exc).__name__
    return {
        "path": path,
        "cloud_calls": len(providers["cloud"].calls),
        "local_calls": len(providers["local"].calls),
        "error": error,
        "raw_email_reached_fake_cloud": any(
            EMAIL in message.content
            for call in providers["cloud"].calls
            for message in call
        ),
    }


async def main() -> None:
    report = {"scope": "Synthetic, offline observations; no real provider or user data"}
    report["redaction"] = [
        await run_case(path, personal=True)
        for path in ("router", "process_text", "begin_stream")
    ]
    report["fallback"] = [
        await run_case(path, fail=True)
        for path in ("router", "process_text", "begin_stream")
    ]
    report["strict_local_action_without_consent"] = [
        await run_case(path, personal=True, action=True, strict=True)
        for path in ("process_text", "begin_stream")
    ]
    with (
        patch(
            "jarvis_core.tools.builtins.browser.fill.is_session_active",
            return_value=True,
        ),
        patch(
            "jarvis_core.tools.builtins.browser.fill.get_current_page",
            AsyncMock(return_value=1),
        ),
        patch(
            "jarvis_core.tools.builtins.browser.fill.fill_ref",
            AsyncMock(return_value='- button "Continue" [ref=e9]'),
        ),
    ):
        result = await BrowserFillTool().execute(
            BrowserFillArgs(ref="e8", value="synthetic"), ToolContext()
        )
    report["browser_fill"] = {
        "returned_keys": sorted(result),
        "snapshot_returned": "snapshot" in result,
    }

    classifier = RuleBasedClassifier()
    report["rule_based_examples"] = []
    for text in (
        "sí",
        "continúa",
        "¿Qué te conté sobre mis preferencias?",
        "recuerda que prefiero té",
        "abre YouTube y busca música",
        "no abras mi correo",
        "explícame qué es un correo",
        "sube el volumen",
    ):
        cls = await classifier.classify(text)
        modality = select_modality(
            text,
            cls,
            has_api_tool=cls.needs_action_tool,
            supervised_available=True,
            active_supervised_session=True,
        )
        report["rule_based_examples"].append(
            {
                "text": text,
                **asdict(cls),
                "modality_with_active_browser": asdict(modality) if modality else None,
            }
        )

    # Rank short paraphrases with the exact hash embedding used by production.
    corpus = [
        "Prefiero tomar té verde.",
        "Mi mascota se llama Luna.",
        "Me gusta programar en Python.",
        "No como carne.",
        "Trabajo mejor por las mañanas.",
        "Me gusta caminar por el parque.",
    ]
    queries = [
        ("¿Cuál es mi bebida favorita?", 0),
        ("¿Cómo se llama mi mascota?", 1),
        ("¿Qué lenguaje de programación me gusta?", 2),
        ("¿Soy vegetariano?", 3),
        ("¿En qué momento del día prefiero trabajar?", 4),
        ("¿Dónde me gusta pasear?", 5),
    ]
    embedder = StubEmbedder()
    vectors = [embedder.embed(text) for text in corpus]
    rows = []
    for query, expected in queries:
        qv = embedder.embed(query)
        rank = sorted(
            range(len(vectors)),
            key=lambda i: sum(
                (a - b) ** 2 for a, b in zip(qv, vectors[i], strict=True)
            ),
        )
        rows.append(
            {
                "query": query,
                "expected": corpus[expected],
                "top1": corpus[rank[0]],
                "correct": rank[0] == expected,
            }
        )
    report["hash_memory_paraphrases"] = {
        "correct_top1": sum(row["correct"] for row in rows),
        "total": len(rows),
        "examples": rows,
        "caveat": "Small illustrative fixture; not a statistical benchmark",
    }

    config = ROOT / "config/router.yaml"
    providers_path = ROOT / "config/providers.yaml"
    if config.is_file() and providers_path.is_file():
        matrix = load_router_config(config)
        registry = load_registry(providers_path, env={})
        try:
            registry.get(matrix.classifier_provider)
            outcome = "resolved"
        except LLMProviderError as exc:
            outcome = str(exc)
        finally:
            await registry.aclose()
        report["host_classifier_registry_lookup"] = {
            "classifier": matrix.classifier_provider,
            "outcome": outcome,
            "scope": "Reproduces host main.py lookup only; does not start the voice client",
        }
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    # Exercise real regex redaction while keeping optional NER models out of
    # this reproducible, synthetic probe.
    with patch("jarvis_core.redact.detector.detect_ner", return_value=[]):
        asyncio.run(main())
