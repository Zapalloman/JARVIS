"""Server-mode wiring: build the orchestrator stack inside the FastAPI app.

Mirrors the CLI/TUI wiring (registry + router + memory + dispatcher →
Orchestrator) so remote nodes talk to the *same* brain, per ADR 0007 —
one Hub, one memory. Best-effort: a missing master key or config logs a
warning and leaves ``/v1/chat`` disabled instead of crashing the server
(the STT/TTS/pairing endpoints still work).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable
from dataclasses import dataclass

from jarvis_core.cli import _build_dispatcher, _build_env, _build_memory, _resolve_config
from jarvis_core.config import get_settings
from jarvis_core.llm.registry import ProviderRegistry, load_registry
from jarvis_core.orchestrator import Orchestrator, make_memory_audit_sink
from jarvis_core.redact.redactor import Redactor
from jarvis_core.router.classifier import (
    Classifier,
    RequestClassifier,
    RuleBasedClassifier,
)
from jarvis_core.router.loader import load_router_config
from jarvis_core.router.router import Router

from .confirm import contextual_confirmation_provider

log = logging.getLogger(__name__)


@dataclass
class GatewayRuntime:
    """Live orchestrator stack owned by the server process."""

    orchestrator: Orchestrator
    _registry: ProviderRegistry
    _close_memory: Awaitable[None]
    _prewarm: asyncio.Task[None] | None = None

    async def aclose(self) -> None:
        if self._prewarm is not None and not self._prewarm.done():
            self._prewarm.cancel()
        await self._registry.aclose()
        await self._close_memory


async def build_runtime() -> GatewayRuntime | None:
    """Build the orchestrator for server mode; None when disabled/unconfigured."""
    settings = get_settings()
    if not settings.gateway_orchestrator:
        log.info("gateway orchestrator disabled (JARVIS_GATEWAY_ORCHESTRATOR=0)")
        return None
    if not settings.master_key:
        log.warning("JARVIS_MASTER_KEY missing — /v1/chat disabled (no memory access)")
        return None

    env = _build_env()
    providers_path = _resolve_config(None, "config/providers.yaml", "config/providers.example.yaml")
    router_path = _resolve_config(None, "config/router.yaml", "config/router.example.yaml")
    if not providers_path.exists() or not router_path.exists():
        log.warning("providers/router config missing — /v1/chat disabled")
        return None

    registry = load_registry(providers_path, env=env)
    matrix = load_router_config(router_path)
    if matrix.classifier_provider == "rule_based":
        classifier: RequestClassifier = RuleBasedClassifier()
    elif matrix.classifier_provider == "hybrid":
        from jarvis_core.router.semantic_classifier import HybridClassifier

        classifier = HybridClassifier()
    else:
        classifier = Classifier(
            registry.get(matrix.classifier_provider),
            model=matrix.classifier_model,
        )

    memory, close_memory = await _build_memory(settings.master_key)
    try:
        router = Router(
            get_provider=registry.get,
            classifier=classifier,
            matrix=matrix,
            strict_local_for_personal=settings.strict_local_for_personal,
            audit_sink=make_memory_audit_sink(memory),
            redactor=Redactor(),
        )
        # Confirmations route to whichever WS connection owns the turn; without a
        # connection-scoped confirmer attached they fail closed (see confirm.py).
        dispatcher = _build_dispatcher(contextual_confirmation_provider)
        orchestrator = Orchestrator(
            memory=memory,
            router=router,
            dispatcher=dispatcher,
            timezone=settings.timezone,
            owner_email=settings.owner_email,
            prefetch_providers=settings.prefetch_providers,
            prefetch_timeout=settings.prefetch_timeout,
        )
    except BaseException:
        # Don't leak the DB engine / HTTP clients when a later step fails —
        # the caller treats any exception as "no /v1/chat", server stays up.
        await close_memory
        await registry.aclose()
        raise
    prewarm = asyncio.create_task(orchestrator.prewarm())
    log.info("gateway orchestrator ready (prewarm running in background)")
    return GatewayRuntime(
        orchestrator=orchestrator,
        _registry=registry,
        _close_memory=close_memory,
        _prewarm=prewarm,
    )
