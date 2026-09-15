#!/usr/bin/env python3
"""Reconcile the configured local history index; print counts/status only.

Uses the same background migration as runtime. The encrypted SQL backup is
validated before vector writes. Re-running resumes after the last acknowledged
turn. No cloud/model download, owner contents, or secrets appear in output.
"""

from __future__ import annotations

import argparse
import asyncio
import json

from sqlalchemy import func, select

from jarvis_core.config import get_settings
from jarvis_core.memory.db import session_scope
from jarvis_core.memory.models import EpisodicReceipt, Turn
from jarvis_core.runtime import build_memory


async def run(timeout: float) -> None:
    settings = get_settings()
    if not settings.master_key:
        raise SystemExit("JARVIS_MASTER_KEY is required")
    if not settings.history_recall_enabled:
        raise SystemExit("Historical recall is disabled by configuration")
    memory, close = await build_memory(settings, settings.master_key)
    try:
        service = memory.episodic
        assert service is not None
        async with asyncio.timeout(timeout):
            while not service.ready:
                if service.status == "unavailable":
                    raise SystemExit(
                        "Index unavailable; SQL is preserved. Check local model, backup key and disk."
                    )
                await asyncio.sleep(0.25)
        async with session_scope(memory._sm) as s:
            source = await s.scalar(
                select(func.count())
                .select_from(Turn)
                .where(
                    Turn.role.in_(["user", "assistant"]),
                )
            )
            indexed = await s.scalar(
                select(func.count())
                .select_from(EpisodicReceipt)
                .where(
                    EpisodicReceipt.index_id == service.index_id,
                )
            )
        print(
            json.dumps(
                {
                    "status": service.status,
                    "index": service.index_id,
                    "eligible_turns": source,
                    "indexed_turns": indexed,
                }
            )
        )
    finally:
        await close


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--timeout",
        type=float,
        default=600,
        help="Seconds to wait for resumable reconciliation (default: 600)",
    )
    try:
        asyncio.run(run(parser.parse_args().timeout))
    except TimeoutError:
        raise SystemExit(
            "Reindex deadline reached; committed progress is retained. Run again."
        ) from None
