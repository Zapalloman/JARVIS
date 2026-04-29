"""Phase 1.2 demo — insert mock turns, recall one, verify encryption at rest.

Usage:
    cd apps/core && uv run python ../../scripts/demo_memory.py

Requires JARVIS_MASTER_KEY in `.env` at repo root. Writes a throw-away DB
under a temporary directory so it never touches your real ./data/.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

from jarvis_core.config import get_settings
from jarvis_core.memory.crypto import MemoryCipher
from jarvis_core.memory.db import init_db, make_engine, make_sessionmaker
from jarvis_core.memory.manager import MemoryManager
from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder


SEED = [
    "el clima en Santiago está despejado",
    "compra leche el viernes",
    "Jarvis se está actualizando",
    "no olvidar firmar el contrato",
    "reunión con el equipo a las 10",
    "la batería del notebook está baja",
    "actualizar el README del proyecto",
    "el usuario prefiere respuestas en español",
    "código en Python para el orquestador",
    "preparar la cena el sábado",
]


async def main() -> int:
    settings = get_settings()
    if not settings.master_key:
        print(
            "[demo] JARVIS_MASTER_KEY no está seteado en .env. Abortando.",
            file=sys.stderr,
        )
        return 2

    with tempfile.TemporaryDirectory(prefix="jarvis-demo-") as tmp:
        tmp_path = Path(tmp)
        db_path = tmp_path / "demo.db"
        lancedb_path = tmp_path / "lancedb"
        db_url = f"sqlite+aiosqlite:///{db_path.as_posix()}"

        engine = make_engine(db_url)
        await init_db(engine)
        sm = make_sessionmaker(engine)
        cipher = MemoryCipher(settings.master_key)
        vec = LanceVectorStore(lancedb_path, StubEmbedder(), cipher)
        mgr = MemoryManager(sm, vec, cipher)

        sess = await mgr.start_session(source="demo", label="phase-1.2")
        print(f"[demo] sesión {sess.id}")

        for text in SEED:
            await mgr.add_turn(session_id=sess.id, role="user", content=text)
        print(f"[demo] insertados {len(SEED)} turns")

        query = "compra leche el viernes"
        hits = await mgr.recall(query, k=3)
        print(f"[demo] recall('{query}') → top {len(hits)}:")
        for h in hits:
            print(f"   - {h.turn_id[:8]}  d={h.distance:.4f}  {h.text!r}")

        # Verify encryption at rest by reading the raw SQLite bytes.
        raw = db_path.read_bytes()
        leaks = [s for s in SEED if s.encode("utf-8") in raw]
        if leaks:
            print(
                f"[demo] FAIL — plaintext encontrado en .db: {leaks}", file=sys.stderr
            )
            return 1
        print(
            f"[demo] OK — ningún plaintext encontrado en {db_path.name} ({len(raw)} bytes)"
        )

        await engine.dispose()
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
