"""Benchmark tool-calling models for browser action turns (KI-25).

Simulates the multi-round tool-loop of a supervised browser turn
("entra a mi correo y léeme el último") against several candidate models and
reports per-round latency, total wall time, and whether each round emitted a
clean `tool_calls` (vs phantom text). No live browser or Google login needed:
the page snapshot is synthetic, so the only variable is the model.

The candidate table uses the user's existing keys (Groq, Moonshot, NVIDIA NIM,
OpenRouter). It does not touch the production `providers.yaml` — once a winner
is picked we wire it into `config/router.yaml`'s `tools_chain`.

Run from apps/core:  uv run python scripts/bench_tool_models.py
Filter:              uv run python scripts/bench_tool_models.py nim-kimi groq-scout
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Load .env from repo root so the keys are available when run via `uv run`.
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

from jarvis_core.llm.base import ChatMessage, ToolCallRequest  # noqa: E402
from jarvis_core.llm.openai_compatible_provider import (  # noqa: E402
    OpenAICompatibleProvider,
)
from jarvis_core.tools.schema import tool_to_openai_schema  # noqa: E402

# ── Candidate models ─────────────────────────────────────────────────────
# (base_url, api_key_env) per backend.
_NIM = ("https://integrate.api.nvidia.com/v1", "NVIDIA_NIM_API_KEY")
_MOONSHOT = ("https://api.moonshot.ai/v1", "MOONSHOT_API_KEY")
_GROQ = ("https://api.groq.com/openai/v1", "GROQ_API_KEY")
_OPENROUTER = ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY")

# thinking-off for NIM reasoning models (kimi/deepseek/nemotron) — we want the
# fast action-turn path, not the long reasoning trace.
_NO_THINK: dict[str, Any] = {"chat_template_kwargs": {"thinking": False}}


@dataclass(frozen=True)
class Candidate:
    name: str
    base_url: str
    api_key_env: str
    model: str
    extra_body: dict[str, Any] | None = None


CANDIDATES: list[Candidate] = [
    # Baseline: current production tool model (Moonshot Kimi K2.6, default cfg).
    Candidate("moonshot-kimi (baseline)", *_MOONSHOT, "kimi-k2.6"),
    # Same Kimi, but FREE on NIM, thinking off.
    Candidate("nim-kimi (no-think)", *_NIM, "moonshotai/kimi-k2.6", _NO_THINK),
    # DeepSeek V4 free on NIM (user was going to pay for this).
    Candidate("nim-deepseek-v4 (no-think)", *_NIM, "deepseek-ai/deepseek-v4-flash", _NO_THINK),
    # Plain instruct models — no reasoning trace, should be fast.
    Candidate("nim-llama-3.3-70b", *_NIM, "meta/llama-3.3-70b-instruct"),
    Candidate(
        "nim-nemotron-super-49b", *_NIM, "nvidia/llama-3.3-nemotron-super-49b-v1.5", _NO_THINK
    ),
    # Gemini Flash via OpenRouter — very fast, strong tool-calling (cheap, paid).
    Candidate("or-gemini-2.5-flash", *_OPENROUTER, "google/gemini-2.5-flash"),
    # Groq LPU baselines.
    Candidate("groq-scout", *_GROQ, "meta-llama/llama-4-scout-17b-16e-instruct"),
    Candidate("groq-qwen3-32b", *_GROQ, "qwen/qwen3-32b"),
]

# ── Tool-set (realistic supervised browser turn, minus Google APIs) ──────


def build_tool_schemas() -> list[dict[str, Any]]:
    """Build OpenAI schemas for a representative supervised tool-set.

    Mirrors what the model sees in a real supervised-browser turn (KI-26 hides
    gmail_/calendar_/drive_). We instantiate the cheap-constructor tools only;
    the exact count (~13) is representative for tool-call cleanliness.
    """
    from jarvis_core.tools.builtins import (
        AppLaunchTool,
        BrowserClickTool,
        BrowserCloseTool,
        BrowserExtractTool,
        BrowserFillTool,
        BrowserOpenTool,
        CodeRunTool,
        FileReadTool,
        FileWriteTool,
        GetTimeTool,
        ShellRunTool,
        WebFetchTool,
        WebSearchTool,
    )

    ws = Path("/tmp/jarvis-bench-ws")
    ws.mkdir(parents=True, exist_ok=True)
    tools = [
        BrowserOpenTool(),
        BrowserClickTool(),
        BrowserExtractTool(),
        BrowserFillTool(),
        BrowserCloseTool(),
        GetTimeTool(),
        WebFetchTool(),
        WebSearchTool(),
        AppLaunchTool(allowed=set()),
        ShellRunTool(workspace=ws),
        FileReadTool(workspace=ws),
        FileWriteTool(workspace=ws),
        CodeRunTool(),
    ]
    return [tool_to_openai_schema(t) for t in tools]


# Synthetic Gmail inbox snapshot (≈1.3 KB) — what browser_extract would return.
_GMAIL_SNAPSHOT = """\
Gmail — Bandeja de entrada (3 no leídos)
─────────────────────────────────────────
1. Banco Estado <alertas@bancoestado.cl>  ·  hace 8 min
   Asunto: Comprobante de transferencia $45.000
   Preview: Estimado cliente, confirmamos su transferencia a Juan Pérez por...
2. GitHub <notifications@github.com>  ·  hace 1 h
   Asunto: [jarvis] PR #41 review requested
   Preview: javier-archdesktop requested your review on "Phase 3g.3 CDP attach"...
3. Marta Soto <marta.soto@gmail.com>  ·  hace 3 h
   Asunto: Almuerzo el sábado?
   Preview: Hola! Te parece si nos juntamos el sábado al mediodía en el centro...
─────────────────────────────────────────
"""

_SYSTEM = (
    "Eres Jarvis, un mayordomo de IA. El usuario te pidió operar SU navegador "
    "supervisado. Usa EXCLUSIVAMENTE las tools browser_* para esta tarea; las "
    "APIs directas (Gmail, etc.) no están disponibles en este turno. Responde "
    "en español, breve."
)
_USER = (
    "Entra a mi correo Gmail (https://mail.google.com) en el navegador y léeme el "
    "mensaje más reciente que me llegó (el de arriba de todo)."
)

_CALL_TIMEOUT_S = 90.0


@dataclass
class RoundResult:
    latency_s: float
    tool_name: str | None
    finish_reason: str | None
    has_clean_tool_call: bool
    content_preview: str
    error: str | None = None


async def run_candidate(c: Candidate) -> list[RoundResult]:
    """Drive a 3-round simulated browser flow and time each model round."""
    api_key = os.environ.get(c.api_key_env, "")
    if not api_key:
        return [RoundResult(0.0, None, None, False, "", f"missing {c.api_key_env}")]

    provider = OpenAICompatibleProvider(
        name=c.name,
        base_url=c.base_url,
        api_key=api_key,
        default_model=c.model,
        extra_body=c.extra_body,
    )
    tools = build_tool_schemas()
    messages: list[ChatMessage] = [
        ChatMessage(role="system", content=_SYSTEM),
        ChatMessage(role="user", content=_USER),
    ]
    rounds: list[RoundResult] = []
    # Synthetic tool results fed back after each model round, by round index.
    synthetic_results = [
        '{"status":"opened","url":"https://mail.google.com/mail/u/0/#inbox"}',
        _GMAIL_SNAPSHOT,
    ]

    try:
        for i in range(3):
            t0 = time.perf_counter()
            try:
                # No temperature override: Moonshot kimi-k2.6 rejects anything
                # but 1, and for a latency benchmark the provider default is fine.
                resp = await asyncio.wait_for(
                    provider.chat(messages, tools=tools, max_tokens=1024),
                    timeout=_CALL_TIMEOUT_S,
                )
            except TimeoutError:
                rounds.append(RoundResult(_CALL_TIMEOUT_S, None, None, False, "", "TIMEOUT"))
                break
            except Exception as e:  # provider/transport/model errors
                rounds.append(
                    RoundResult(time.perf_counter() - t0, None, None, False, "", str(e)[:200])
                )
                break
            dt = time.perf_counter() - t0

            tc = resp.tool_calls[0] if resp.tool_calls else None
            clean = tc is not None and bool(tc.name)
            rounds.append(
                RoundResult(
                    latency_s=dt,
                    tool_name=tc.name if tc else None,
                    finish_reason=resp.finish_reason,
                    has_clean_tool_call=clean,
                    content_preview=(resp.content or "")[:80].replace("\n", " "),
                )
            )

            # If the model produced a final text answer (no tool call), stop.
            if tc is None:
                break

            # Echo the assistant tool-call + feed the synthetic tool result.
            messages.append(
                ChatMessage(
                    role="assistant",
                    content=resp.content,
                    tool_calls=[ToolCallRequest(tc.id, tc.name, tc.arguments)],
                    reasoning_content=resp.reasoning,
                )
            )
            result = synthetic_results[i] if i < len(synthetic_results) else "{}"
            messages.append(ChatMessage(role="tool", content=result, tool_call_id=tc.id))
    finally:
        await provider.aclose()

    return rounds


def fmt_rounds(name: str, rounds: list[RoundResult]) -> str:
    if rounds and rounds[0].error and rounds[0].latency_s == 0.0:
        return f"  {name:<32} SKIPPED ({rounds[0].error})"

    total = sum(r.latency_s for r in rounds)
    lines = [f"  {name:<32} total={total:6.1f}s  rounds={len(rounds)}"]
    for idx, r in enumerate(rounds, 1):
        if r.error:
            lines.append(f"      r{idx}: {r.latency_s:5.1f}s  ERROR: {r.error}")
            continue
        mark = "✓tool" if r.has_clean_tool_call else "·text"
        what = r.tool_name or f'"{r.content_preview}"'
        lines.append(f"      r{idx}: {r.latency_s:5.1f}s  {mark}  finish={r.finish_reason}  {what}")
    return "\n".join(lines)


async def main() -> None:
    wanted = set(sys.argv[1:])
    cands = [c for c in CANDIDATES if not wanted or c.name.split()[0] in wanted or c.name in wanted]
    if not cands:
        print(f"No candidates match {wanted}. Known: {[c.name for c in CANDIDATES]}")
        return

    print(f"\nBenchmarking {len(cands)} model(s) — 3-round browser flow, synthetic snapshot\n")
    results: list[tuple[Candidate, list[RoundResult]]] = []
    for c in cands:
        print(f"→ {c.name} ({c.model}) ...", flush=True)
        rounds = await run_candidate(c)
        print(fmt_rounds(c.name, rounds))
        results.append((c, rounds))
        print()

    # Ranking by total latency among runs that completed without error.
    print("─" * 60)
    print("RANKING (lowest total latency, clean tool_calls):\n")
    ranked = []
    for c, rounds in results:
        if rounds and rounds[0].error and rounds[0].latency_s == 0.0:
            continue
        had_error = any(r.error for r in rounds)
        total = sum(r.latency_s for r in rounds)
        # Task is "completed" only if the model actually read the page
        # (called browser_extract) AND ended with a plain-text answer.
        read_page = any(r.tool_name == "browser_extract" for r in rounds)
        ended_text = bool(rounds) and rounds[-1].tool_name is None and not rounds[-1].error
        completed = read_page and ended_text
        ranked.append((total, had_error, completed, c.name, len(rounds)))
    # Sort: completed runs first, then by total latency.
    ranked.sort(key=lambda x: (not x[2], x[0]))
    for total, had_error, completed, name, nrounds in ranked:
        flags = []
        if not completed:
            flags.append("✗bailed")
        if had_error:
            flags.append("⚠error")
        flag_s = ("  " + " ".join(flags)) if flags else "  ✓completed"
        print(f"  {total:6.1f}s  {name:<32} ({nrounds} rounds){flag_s}")
    print()


if __name__ == "__main__":
    asyncio.run(main())
