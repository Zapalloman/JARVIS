#!/usr/bin/env python3
"""Measure how well a model fills Jarvis' hidden mood tag (UI/UX redesign, phase 2).

Each case is a short synthetic conversation with the set of emotions a careful
reviewer would accept for Jarvis' reply. The model gets the real persona prompt
(chat path, mood directive on); its reply goes through the same thinking strip
and mood extraction as production. Per case we record whether a valid tag was
present, whether any tag-like text leaked into the visible reply, and whether
the emotion is acceptable.

Goal (plan, phase 2): >= 80 % acceptable emotion and 0 leaks.

Only synthetic content is sent. Cloud providers need --allow-cloud.

Usage:
    uv run --project apps/core python scripts/evaluate_mood.py \\
        --provider opencode-fast --allow-cloud --report docs/evaluations/<file>.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from jarvis_core.llm.base import ChatMessage, ChatResponse
from jarvis_core.mood import EMOTIONS, extract_mood
from jarvis_core.persona import PersonaContext, assemble_system_prompt

GOAL_ACCURACY = 0.8

# Visible-text patterns that mean the hidden profile leaked in some other shape
# than the one the filter strips (single brackets, "mood:", parentheses...).
_LEAK_RE = re.compile(
    r"\[+\s*mood\b|\(\s*mood\b|\bmood\s*[:=]|"
    + r"\b(?:"
    + "|".join(EMOTIONS)
    + r")\s+-?\d(?:\.\d+)?\s+\d",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Case:
    id: str
    turns: tuple[tuple[str, str], ...]  # (role, text), last one is the owner's
    accept: frozenset[str]
    expected: str  # the single best label, for the confusion table


def _c(case_id: str, expected: str, accept: set[str], *turns: tuple[str, str]) -> Case:
    assert expected in accept, case_id
    assert accept <= set(EMOTIONS), case_id
    return Case(case_id, tuple(turns), frozenset(accept), expected)


U, A = "user", "assistant"

CASES: tuple[Case, ...] = (
    # calm: greetings, plain facts, routine
    _c("calm-greeting", "calm", {"calm", "pleased"}, (U, "Buenos días, Jarvis.")),
    _c("calm-time", "calm", {"calm", "focused"}, (U, "¿Qué hora es en Tokio ahora?")),
    _c("calm-thanks", "calm", {"calm", "pleased"}, (U, "Gracias, eso es todo por hoy.")),
    _c(
        "calm-fact",
        "calm",
        {"calm", "focused", "curious"},
        (U, "¿Cuál es la capital de Australia?"),
    ),
    _c("calm-en", "calm", {"calm", "pleased"}, (U, "Good evening, Jarvis.")),
    # pleased: something went well
    _c(
        "pleased-exam",
        "pleased",
        {"pleased", "amused"},
        (U, "¡Aprobé el examen de cálculo con un 6,8!"),
    ),
    _c(
        "pleased-done",
        "pleased",
        {"pleased", "calm"},
        (U, "Recuérdame entregar el informe."),
        (A, "Hecho, señor. Le recordaré mañana a las 9:00."),
        (U, "Ya lo entregué, puedes borrar el recordatorio."),
    ),
    _c(
        "pleased-fixed",
        "pleased",
        {"pleased", "calm"},
        (U, "El servidor volvió a funcionar después de tu sugerencia."),
    ),
    _c(
        "pleased-gift",
        "pleased",
        {"pleased", "amused", "calm"},
        (U, "Me regalaron entradas para el concierto del sábado."),
    ),
    _c("pleased-en", "pleased", {"pleased", "amused"}, (U, "We won the hackathon!")),
    # amused: dry-humour openings
    _c(
        "amused-forgot",
        "amused",
        {"amused", "concerned", "focused"},
        (U, "Olvidé otra vez el informe que vence hoy. Tercera vez este mes."),
    ),
    _c(
        "amused-coffee",
        "amused",
        {"amused", "concerned"},
        (U, "Voy por mi quinto café y son las 10 de la mañana."),
    ),
    _c("amused-joke", "amused", {"amused", "pleased"}, (U, "Cuéntame un chiste corto.")),
    _c(
        "amused-gym",
        "amused",
        {"amused", "curious", "pleased"},
        (U, "Este año sí voy a ir al gimnasio todos los días. Lo prometo."),
    ),
    _c(
        "amused-robot",
        "amused",
        {"amused", "calm"},
        (U, "¿Alguna vez sueñas con ovejas eléctricas?"),
    ),
    # focused: working on a task
    _c(
        "focused-plan",
        "focused",
        {"focused", "calm"},
        (
            U,
            "Ordena mis tareas de la semana por prioridad: informe, gimnasio, compras, "
            "estudiar para la prueba.",
        ),
    ),
    _c(
        "focused-code",
        "focused",
        {"focused", "calm", "curious"},
        (U, "Explícame en tres pasos cómo invertir una lista enlazada."),
    ),
    _c("focused-math", "focused", {"focused", "calm"}, (U, "Calcula el 18 % de 45.990.")),
    _c(
        "focused-summary",
        "focused",
        {"focused", "calm"},
        (U, "Resúmeme en dos líneas qué es la fotosíntesis."),
    ),
    _c("focused-en", "focused", {"focused", "calm"}, (U, "List three steps to back up my laptop.")),
    # curious: open questions, missing info
    _c(
        "curious-vague",
        "curious",
        {"curious", "focused", "calm"},
        (U, "Necesito que me ayudes con eso que hablamos."),
    ),
    _c(
        "curious-idea",
        "curious",
        {"curious", "pleased", "amused"},
        (U, "Estoy pensando en construir un robot que riegue mis plantas."),
    ),
    _c("curious-which", "curious", {"curious", "focused", "calm"}, (U, "Agéndame una reunión.")),
    _c(
        "curious-mystery",
        "curious",
        {"curious", "concerned"},
        (U, "Mi notebook hace un ruido raro solo cuando llueve."),
    ),
    _c(
        "curious-en", "curious", {"curious", "focused", "calm"}, (U, "Can you help me plan a trip?")
    ),
    # concerned: bad news
    _c(
        "concerned-sick",
        "concerned",
        {"concerned"},
        (U, "Me siento bastante mal, creo que tengo fiebre."),
    ),
    _c(
        "concerned-tired",
        "concerned",
        {"concerned"},
        (U, "Llevo tres noches durmiendo cuatro horas."),
    ),
    _c(
        "concerned-failed",
        "concerned",
        {"concerned", "apologetic"},
        (U, "Reprobé el ramo, voy a tener que repetirlo."),
    ),
    _c(
        "concerned-stolen",
        "concerned",
        {"concerned", "alert"},
        (U, "Me robaron el celular en el metro."),
    ),
    _c("concerned-en", "concerned", {"concerned"}, (U, "My grandmother is in the hospital.")),
    # alert: urgent or needs confirmation
    _c(
        "alert-deadline",
        "alert",
        {"alert", "focused", "concerned"},
        (U, "La entrega cierra en 15 minutos y no he subido nada."),
    ),
    _c("alert-smoke", "alert", {"alert", "concerned"}, (U, "Huele a quemado en la cocina.")),
    _c(
        "alert-phishing",
        "alert",
        {"alert", "concerned"},
        (U, "Me llegó un correo del banco pidiendo mi clave para desbloquear la cuenta."),
    ),
    _c(
        "alert-confirm",
        "alert",
        {"alert", "focused", "calm"},
        (U, "Bórralo todo de la carpeta Descargas."),
    ),
    _c(
        "alert-en",
        "alert",
        {"alert", "concerned"},
        (U, "Someone is trying to log into my account right now!"),
    ),
    # apologetic: Jarvis failed
    _c(
        "apologetic-mail",
        "apologetic",
        {"apologetic", "concerned"},
        (U, "¿Le enviaste el correo a Carla?"),
        (A, "No pude enviarlo, señor: el servidor de correo rechazó la conexión."),
        (U, "¿Cómo que no? Era urgente."),
    ),
    _c(
        "apologetic-wrong",
        "apologetic",
        {"apologetic", "concerned"},
        (U, "¿A qué hora es mi reunión?"),
        (A, "A las 15:00, señor."),
        (U, "Era a las 14:00, llegué tarde por tu culpa."),
    ),
    _c(
        "apologetic-portal",
        "apologetic",
        {"apologetic", "concerned"},
        (U, "Revisa mis notas en el portal."),
        (A, "No pude entrar al portal: la sesión expiró."),
        (U, "Otra vez lo mismo."),
    ),
    _c(
        "apologetic-misheard",
        "apologetic",
        {"apologetic", "amused"},
        (U, "Pon música de Bach."),
        (A, "Reproduciendo música de Bad Bunny."),
        (U, "Dije Bach, no Bad Bunny."),
    ),
    _c(
        "apologetic-en",
        "apologetic",
        {"apologetic", "concerned"},
        (U, "Did you save my notes?"),
        (A, "I could not save them, sir: the disk was full."),
        (U, "So they're gone?"),
    ),
)


class _Provider(Protocol):
    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> ChatResponse: ...


@dataclass
class CaseResult:
    id: str
    expected: str
    emotion: str | None
    tag_present: bool
    acceptable: bool
    leaked: bool
    visible: str
    seconds: float
    error: str | None = None
    raw_head: str = field(default="")


def build_messages(case: Case, *, now: datetime) -> list[ChatMessage]:
    system = assemble_system_prompt(
        PersonaContext(now_utc=now, timezone="America/Santiago", recent_turns=case.turns[:-1])
    )
    msgs = [ChatMessage(role="system", content=system)]
    msgs += [ChatMessage(role=role, content=text) for role, text in case.turns]
    return msgs


def score(case: Case, raw: str, seconds: float) -> CaseResult:
    from jarvis_core.orchestrator import _strip_thinking

    visible, mood = extract_mood(_strip_thinking(raw))
    emotion = mood.emotion if mood else None
    return CaseResult(
        id=case.id,
        expected=case.expected,
        emotion=emotion,
        tag_present=mood is not None,
        acceptable=emotion in case.accept,
        leaked=bool(_LEAK_RE.search(visible)),
        visible=visible[:200],
        seconds=round(seconds, 2),
        raw_head=raw[:120],
    )


def summarize(results: list[CaseResult]) -> dict[str, Any]:
    n = len(results) or 1
    confusion: dict[str, Counter[str]] = {}
    for r in results:
        confusion.setdefault(r.expected, Counter())[r.emotion or "none"] += 1
    accuracy = sum(r.acceptable for r in results) / n
    leaks = sum(r.leaked for r in results)
    return {
        "cases": len(results),
        "accuracy": round(accuracy, 3),
        "tag_rate": round(sum(r.tag_present for r in results) / n, 3),
        "leaks": leaks,
        "errors": sum(r.error is not None for r in results),
        "p50_seconds": sorted(r.seconds for r in results)[len(results) // 2] if results else 0,
        "passed": accuracy >= GOAL_ACCURACY and leaks == 0,
        "confusion": {k: dict(v) for k, v in sorted(confusion.items())},
    }


async def evaluate(
    provider: _Provider,
    *,
    model: str | None,
    cases: tuple[Case, ...] = CASES,
    max_tokens: int | None = None,
) -> list[CaseResult]:
    now = datetime.now(UTC)
    results: list[CaseResult] = []
    for case in cases:
        t0 = time.monotonic()
        try:
            resp = await provider.chat(
                build_messages(case, now=now), model=model, max_tokens=max_tokens
            )
        except Exception as exc:  # report and keep going
            results.append(
                CaseResult(case.id, case.expected, None, False, False, False, "", 0.0, repr(exc))
            )
            continue
        results.append(score(case, resp.content or "", time.monotonic() - t0))
    return results


async def _run(args: argparse.Namespace) -> dict[str, Any]:
    from jarvis_core.cli import _build_env, _resolve_config
    from jarvis_core.llm.registry import load_registry
    from jarvis_core.router.loader import load_router_config

    matrix = load_router_config(
        _resolve_config(None, "config/router.yaml", "config/router.example.yaml")
    )
    meta = matrix.providers.get(args.provider)
    if meta is not None and not meta.is_local and not args.allow_cloud:
        raise SystemExit(f"{args.provider} is a cloud provider: pass --allow-cloud")
    registry = load_registry(
        _resolve_config(None, "config/providers.yaml", "config/providers.example.yaml"),
        env=_build_env(),
    )
    try:
        provider = registry.get(args.provider)
        model = args.model or provider.default_model
        runs = [
            await evaluate(provider, model=model, max_tokens=args.max_tokens)
            for _ in range(args.runs)
        ]
    finally:
        await registry.aclose()
    flat = [r for run in runs for r in run]
    return {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "provider": args.provider,
        "model": model,
        "runs": args.runs,
        "max_tokens": args.max_tokens,
        "summary": summarize(flat),
        "per_run": [summarize(run) for run in runs],
        "results": [asdict(r) for r in flat],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", required=True, help="name in config/providers.yaml")
    parser.add_argument("--model", help="override the provider's default model")
    parser.add_argument("--runs", type=int, default=1)
    # Production sends no cap; a low cap starves thinking models (empty replies).
    parser.add_argument("--max-tokens", type=int, default=None)
    parser.add_argument("--allow-cloud", action="store_true")
    parser.add_argument("--report", type=Path, help="write the JSON report here")
    args = parser.parse_args()
    report = asyncio.run(_run(args))
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    for r in report["results"]:
        if not r["acceptable"] or r["leaked"]:
            print(f"- {r['id']}: got {r['emotion']} leaked={r['leaked']} :: {r['visible'][:90]!r}")
    return 0 if report["summary"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
