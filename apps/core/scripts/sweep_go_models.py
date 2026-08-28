"""Sweep every model on the OpenCode Go flat plan with a 1-round tool-call probe.

For each model the Go endpoint advertises, send ONE synthetic supervised-browser
request with the real tool schemas and report: latency, whether it emitted a
clean structured `tool_calls` (vs phantom text / text-only), and any error
(HTTP 500, unavailable, etc.). This is the cheap first pass over ALL models;
the deep 5-round harness (bench_tool_models.py) is for the winners.

No production config is touched. Flat $10/mo plan — no per-call billing.

Run from apps/core:  uv run python scripts/sweep_go_models.py
"""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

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

from jarvis_core.llm.base import ChatMessage  # noqa: E402
from jarvis_core.llm.openai_compatible_provider import (  # noqa: E402
    OpenAICompatibleProvider,
)
from jarvis_core.tools.schema import tool_to_openai_schema  # noqa: E402
from bench_tool_models import build_tool_schemas  # noqa: E402

_BASE = "https://opencode.ai/zen/go/v1"
_KEY = os.environ.get("OPENCODE_API_KEY", "")

_SYSTEM = (
    "Eres Jarvis, un mayordomo de IA. El usuario te pidió operar SU navegador "
    "supervisado. Usa EXCLUSIVAMENTE las tools browser_*; responde en español, breve."
)
_USER = "Abre mi correo Gmail (https://mail.google.com) en el navegador."

_TIMEOUT = 60.0


async def probe(model: str) -> dict[str, object]:
    provider = OpenAICompatibleProvider(
        name=model,
        base_url=_BASE,
        api_key=_KEY,
        default_model=model,
    )
    try:
        t0 = time.perf_counter()
        try:
            resp = await asyncio.wait_for(
                provider.chat(
                    [ChatMessage(role="system", content=_SYSTEM), ChatMessage(role="user", content=_USER)],
                    tools=build_tool_schemas(),
                    max_tokens=512,
                ),
                timeout=_TIMEOUT,
            )
        except TimeoutError:
            return {"model": model, "latency_s": _TIMEOUT, "tool": None, "clean": False, "note": "TIMEOUT"}
        except Exception as e:  # provider/transport/model errors
            return {"model": model, "latency_s": round(time.perf_counter() - t0, 1), "tool": None, "clean": False, "note": str(e)[:160]}
        dt = round(time.perf_counter() - t0, 1)
        tc = resp.tool_calls[0] if resp.tool_calls else None
        clean = tc is not None and bool(tc.name)
        note = ""
        if tc is None:
            note = f"text: {resp.content[:40]!r}"
        return {"model": model, "latency_s": dt, "tool": tc.name if tc else None, "clean": clean, "note": note}
    finally:
        await provider.aclose()


async def main() -> None:
    from openai import AsyncOpenAI

    if not _KEY:
        print("OPENCODE_API_KEY missing")
        return
    client = AsyncOpenAI(base_url=_BASE, api_key=_KEY)
    models = sorted(m.id for m in (await client.models.list()).data)
    await client.close()
    print(f"Sweeping {len(models)} OpenCode Go models — 1-round tool-call probe\n")

    rows: list[dict[str, object]] = []
    for m in models:
        r = await probe(m)
        rows.append(r)
        mark = "✓tool" if r["clean"] else ("·text" if r["tool"] is None and "text:" in str(r["note"]) else "✗err")
        print(f"  {r['model']:<28} {r['latency_s']:>5.1f}s  {mark:<5} {r['tool'] or ''} {r['note']}")

    print("\nCLEAN TOOL-CALL MODELS (sorted by latency):")
    clean = [r for r in rows if r["clean"]]
    clean.sort(key=lambda r: float(r["latency_s"]))
    for r in clean:
        print(f"  {float(r['latency_s']):5.1f}s  {r['model']}")
    errs = [r for r in rows if not r["clean"] and r["note"] and str(r["note"]) not in ("", "TIMEOUT")]
    if errs:
        print("\nERROR / TEXT-ONLY (not tool-calling):")
        for r in errs:
            print(f"  {r['model']:<28} {r['note']}")


if __name__ == "__main__":
    asyncio.run(main())