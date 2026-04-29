"""End-to-end smoke test: load registry, send one prompt, print the reply.

Usage:

    uv run jarvis-llm-smoke "hola"
    uv run jarvis-llm-smoke --provider nim-cloud "hello"
    uv run jarvis-llm-smoke --config config/providers.yaml "test"

Reads `config/providers.yaml` if present, otherwise falls back to
`config/providers.example.yaml`. Exits non-zero on any provider error so it
can be wired into CI later.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from dotenv import dotenv_values

from jarvis_core.config import ENV_FILE, REPO_ROOT
from jarvis_core.llm.base import ChatMessage, LLMProviderError
from jarvis_core.llm.registry import load_registry


def _build_env() -> dict[str, str]:
    """Merge process env with `.env` (process env wins).

    `pydantic-settings` only loads `.env` when something instantiates
    `Settings()`. The registry doesn't, so we load `.env` here so smoke runs
    pick up `NVIDIA_NIM_API_KEY` etc. without needing `set -a; source .env`.
    """
    merged = {k: v for k, v in dotenv_values(ENV_FILE).items() if v is not None}
    merged.update(os.environ)
    return merged


def _resolve_config(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.is_absolute():
            p = (REPO_ROOT / p).resolve()
        return p
    real = REPO_ROOT / "config" / "providers.yaml"
    if real.exists():
        return real
    return REPO_ROOT / "config" / "providers.example.yaml"


async def _run(prompt: str, provider_name: str | None, model: str | None, config_path: Path) -> int:
    registry = load_registry(config_path, env=_build_env())
    provider = registry.get(provider_name)
    try:
        health = await provider.health()
        if not health.ok:
            print(f"[health] {provider.name}: not ok — {health.detail}", file=sys.stderr)
            return 2
        resp = await provider.chat(
            [ChatMessage(role="user", content=prompt)],
            model=model,
            max_tokens=256,
        )
    finally:
        await registry.aclose()

    if resp.reasoning:
        print(f"[reasoning]\n{resp.reasoning}\n")
    print(resp.content)
    print(
        f"\n— {resp.provider} / {resp.model} "
        f"(prompt={resp.usage.prompt_tokens}, completion={resp.usage.completion_tokens})",
        file=sys.stderr,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jarvis-llm-smoke")
    parser.add_argument("prompt", help="Single user prompt to send.")
    parser.add_argument("--provider", default=None, help="Registry name; defaults to YAML default.")
    parser.add_argument("--model", default=None, help="Override the provider's default model.")
    parser.add_argument("--config", default=None, help="Path to providers.yaml.")
    args = parser.parse_args(argv)

    config = _resolve_config(args.config)
    if not config.exists():
        print(f"config not found: {config}", file=sys.stderr)
        return 1
    try:
        return asyncio.run(_run(args.prompt, args.provider, args.model, config))
    except LLMProviderError as e:
        print(f"[error] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
