"""Compare the current routing pipeline with TypeSafe Jev on labeled requests.

Offline, synthetic data only (scripts/fixtures/routing_eval.jsonl): no owner
memory, accounts or history are read. The current pipeline is the
deterministic part of a turn — memory_request, TurnIntent and the rule-based
classifier (``--hybrid`` swaps in the kNN classifier). Jev runs when
TYPESAFE_API_KEY or OPENROUTER_API_KEY is set (TypeSafe preferred); otherwise
the script reports the current pipeline.

    apps/core/.venv/bin/python scripts/jev_routing_eval.py \
        --report docs/evaluations/jev-routing.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path
from typing import Any

from jarvis_core.config import get_settings
from jarvis_core.memory.conversation import memory_request
from jarvis_core.router.classifier import RequestClassifier, RuleBasedClassifier
from jarvis_core.router.jev_advisor import (
    JevAdvisor,
    TurnState,
    current_labels,
    resolve_jev_endpoint,
)
from jarvis_core.router.turn_intent import resolve_turn_intent

DATA = Path(__file__).parent / "fixtures" / "routing_eval.jsonl"


async def current(classifier: RequestClassifier, case: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    state = case["state"]
    intent = resolve_turn_intent(
        case["text"],
        has_context=state["browser_page_open"],
        has_target=state["item_selected"],
    )
    c = await classifier.classify(case["text"])
    labels = current_labels(
        memory=memory_request(case["text"]) is not None,
        turn_operation=intent.operation,
        has_query=bool(intent.query),
        needs_action_tool=c.needs_action_tool,
        needs_realtime=c.needs_realtime,
    )
    labels["personal"] = c.sensitivity != "technical-public"
    labels["latency_ms"] = round((time.monotonic() - started) * 1000, 1)
    return labels


async def jev(advisor: JevAdvisor, case: dict[str, Any], threshold: float) -> dict[str, Any]:
    d = await advisor.decide(case["text"], TurnState(**case["state"]))
    return {
        "operation": d.operation,
        "confidence": d.operation_confidence,
        "negated": d.negated is not None and d.negated >= threshold,
        "reference": d.reference is not None and d.reference >= threshold,
        "personal": d.personal is not None and d.personal >= threshold,
        "latency_ms": d.latency_ms,
        "error": d.error,
    }


def score(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for field in ("operation", "negated", "personal") + (("reference",) if key == "jev" else ()):
        # A forbidden action has no operation to route; score only its negation.
        scored = [r for r in rows if field != "operation" or not r["gold"]["negated"]]
        hits = [r for r in scored if r[key] and r[key].get(field) == r["gold"][field]]
        out[field] = round(len(hits) / len(scored), 3)
    lat = [r[key]["latency_ms"] for r in rows if r[key] and r[key].get("latency_ms") is not None]
    if lat:
        out["latency_p50_ms"] = round(statistics.median(lat), 1)
        out["latency_p95_ms"] = round(sorted(lat)[max(0, int(len(lat) * 0.95) - 1)], 1)
    if key == "jev":
        out["errors"] = sum(1 for r in rows if r["jev"].get("error"))
    return out


async def main(args: argparse.Namespace) -> None:
    cases = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line]
    if args.hybrid:
        from jarvis_core.router.semantic_classifier import HybridClassifier

        classifier: RequestClassifier = HybridClassifier()
    else:
        classifier = RuleBasedClassifier()
    settings = get_settings()  # reads .env as well as the process environment
    endpoint = resolve_jev_endpoint(
        settings.typesafe_api_key, settings.openrouter_api_key, settings.opencode_api_key
    )
    advisor = (
        JevAdvisor(
            endpoint.api_key,
            base_url=endpoint.base_url,
            model=endpoint.model,
            timeout=args.timeout,
        )
        if endpoint
        else None
    )
    rows: list[dict[str, Any]] = []
    try:
        for case in cases:
            row: dict[str, Any] = {
                "text": case["text"],
                "gold": {k: case[k] for k in ("operation", "negated", "reference", "personal")},
                "current": await current(classifier, case),
                "jev": await jev(advisor, case, args.threshold) if advisor else None,
            }
            rows.append(row)
            if args.verbose:
                print(json.dumps(row, ensure_ascii=False))
    finally:
        if advisor is not None:
            await advisor.aclose()

    summary: dict[str, Any] = {"cases": len(rows), "current": score(rows, "current")}
    if advisor is not None:
        summary["jev"] = score(rows, "jev")
        summary["model"] = endpoint.model if endpoint else None
        summary["endpoint"] = endpoint.base_url if endpoint else None
    misses = [
        {"text": r["text"], "gold": r["gold"]["operation"], "current": r["current"]["operation"]}
        | ({"jev": r["jev"]["operation"]} if r["jev"] else {})
        for r in rows
        if not r["gold"]["negated"]
        and (
            r["current"]["operation"] != r["gold"]["operation"]
            or (r["jev"] and r["jev"]["operation"] != r["gold"]["operation"])
        )
    ]
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"{len(misses)} cases where at least one router missed the operation")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(
                {"summary": summary, "misses": misses, "rows": rows}, indent=2, ensure_ascii=False
            )
            + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--hybrid", action="store_true", help="use the kNN hybrid classifier")
    parser.add_argument("--threshold", type=float, default=0.5, help="noul yes threshold")
    parser.add_argument("--timeout", type=float, default=5.0)
    parser.add_argument("-v", "--verbose", action="store_true")
    asyncio.run(main(parser.parse_args()))
