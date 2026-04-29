"""End-to-end smoke for the router.

Loads the providers + router YAMLs, classifies each prompt, runs the policy,
prints the resulting route. With `--call`, also invokes the chosen provider
chain and prints the response. Without `--call` the router runs its own
classify→decide flow without making the final chat call.

Usage:

    uv run jarvis-router-smoke "qué hora es"
    uv run jarvis-router-smoke --batch
    uv run jarvis-router-smoke --batch --call

Exits non-zero on any error so it can be wired into CI later.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from jarvis_core.config import ENV_FILE, REPO_ROOT
from jarvis_core.llm.base import ChatMessage, LLMProviderError
from jarvis_core.llm.registry import ProviderRegistry, load_registry
from jarvis_core.router.classifier import Classification, Classifier
from jarvis_core.router.loader import load_router_config
from jarvis_core.router.policy import RoutingMatrix, decide
from jarvis_core.router.router import (
    ConsentRequiredError,
    Router,
    RouterError,
    RouterEvent,
)

# Five representative prompts covering the corners of the matrix.
DEFAULT_BATCH: list[str] = [
    "hola, ¿qué tal?",  # trivial / technical-public
    "explícame qué es un trie",  # standard / technical-public
    "diseña un planner jerárquico para un agente con memoria de largo plazo",
    # ↑ hard / technical-public
    "resume los últimos correos de mi bandeja sobre el proyecto X",
    # ↑ standard / personal-sensitive — surfaces consent gate when strict-local off
    "compara mi voiceprint con la última grabación",
    # ↑ biometric — must stay local
]


@dataclass
class _Args:
    prompts: list[str]
    batch: bool
    call: bool
    consent: bool
    strict_local: bool
    config_router: str | None
    config_providers: str | None
    classifier_model: str | None


def _parse(argv: list[str] | None) -> _Args:
    p = argparse.ArgumentParser(prog="jarvis-router-smoke")
    p.add_argument("prompts", nargs="*", help="Prompts to route. Ignored with --batch.")
    p.add_argument("--batch", action="store_true", help="Run the default 5-prompt fixture.")
    p.add_argument(
        "--call",
        action="store_true",
        help="Actually call the chosen provider chain (otherwise classify+decide only).",
    )
    p.add_argument(
        "--consent",
        action="store_true",
        help="Pretend the user granted consent for personal-sensitive cloud routes.",
    )
    p.add_argument(
        "--no-strict-local",
        dest="strict_local",
        action="store_false",
        default=True,
        help="Disable strict-local-for-personal so cloud is in the chain.",
    )
    p.add_argument("--config-router", default=None)
    p.add_argument("--config-providers", default=None)
    p.add_argument(
        "--classifier-model",
        default=None,
        help="Override the classifier model (e.g. mistral:7b) without editing router.yaml.",
    )
    args = p.parse_args(argv)
    prompts = list(DEFAULT_BATCH) if args.batch else list(args.prompts)
    if not prompts:
        p.error("provide at least one prompt or pass --batch")
    return _Args(
        prompts=prompts,
        batch=args.batch,
        call=args.call,
        consent=args.consent,
        strict_local=args.strict_local,
        config_router=args.config_router,
        config_providers=args.config_providers,
        classifier_model=args.classifier_model,
    )


def _build_env() -> dict[str, str]:
    merged = {k: v for k, v in dotenv_values(ENV_FILE).items() if v is not None}
    merged.update(os.environ)
    return merged


def _resolve(explicit: str | None, default_real: str, default_example: str) -> Path:
    if explicit:
        p = Path(explicit)
        return p if p.is_absolute() else (REPO_ROOT / p).resolve()
    real = REPO_ROOT / default_real
    return real if real.exists() else (REPO_ROOT / default_example)


async def _print_decision(
    prompt: str, classification: Classification, matrix: RoutingMatrix, strict_local: bool
) -> None:
    decision = decide(classification, matrix, strict_local_for_personal=strict_local)
    print(f"  classification: {classification.difficulty} / {classification.sensitivity}")
    print(f"  rationale     : {classification.rationale}")
    print(
        f"  primary       : {decision.primary.provider_name}"
        + (" [consent]" if decision.primary.requires_consent else "")
        + (" [redact]" if decision.primary.requires_redaction else "")
    )
    if decision.fallbacks:
        chain = ", ".join(c.provider_name for c in decision.fallbacks)
        print(f"  fallbacks     : {chain}")


async def _dry(prompt: str, classifier: Classifier, matrix: RoutingMatrix, strict: bool) -> None:
    classification = await classifier.classify(prompt)
    await _print_decision(prompt, classification, matrix, strict)


async def _full(prompt: str, router: Router, consent: bool) -> None:
    try:
        response, decision = await router.route(
            [ChatMessage(role="user", content=prompt)],
            consent_granted=consent,
        )
    except ConsentRequiredError as e:
        print(f"  → consent required for {e.decision.primary.provider_name}; skipped.")
        return
    except RouterError as e:
        print(f"  → all providers failed: {e}")
        return
    cls = decision.classification
    print(f"  classification: {cls.difficulty} / {cls.sensitivity}")
    print(f"  served by     : {response.provider} / {response.model}")
    snippet = response.content.strip().splitlines()[0][:120]
    print(f"  reply         : {snippet}")


async def _emit(event: RouterEvent) -> None:
    # Light tracing to stderr so the route decisions are auditable.
    print(f"[event] {event.kind}: {event.data}", file=sys.stderr)


async def _run(args: _Args) -> int:
    env = _build_env()
    providers_path = _resolve(
        args.config_providers, "config/providers.yaml", "config/providers.example.yaml"
    )
    router_path = _resolve(args.config_router, "config/router.yaml", "config/router.example.yaml")
    if not providers_path.exists():
        print(f"providers config not found: {providers_path}", file=sys.stderr)
        return 1
    if not router_path.exists():
        print(f"router config not found: {router_path}", file=sys.stderr)
        return 1

    registry: ProviderRegistry = load_registry(providers_path, env=env)
    matrix = load_router_config(router_path)
    classifier_provider = registry.get(matrix.classifier_provider)
    classifier_model = args.classifier_model or matrix.classifier_model
    classifier = Classifier(classifier_provider, model=classifier_model)

    router = Router(
        get_provider=registry.get,
        classifier=classifier,
        matrix=matrix,
        strict_local_for_personal=args.strict_local,
        audit_sink=_emit,
    )

    try:
        for prompt in args.prompts:
            print(f"\n> {prompt!r}")
            if args.call:
                await _full(prompt, router, args.consent)
            else:
                await _dry(prompt, classifier, matrix, args.strict_local)
    finally:
        await registry.aclose()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    try:
        return asyncio.run(_run(args))
    except LLMProviderError as e:
        print(f"[error] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
