"""End-to-end memory manager flow: turns, recall, facts, audit."""

from __future__ import annotations

import asyncio
from pathlib import Path

from jarvis_core.memory.manager import MemoryManager


async def test_add_turn_persists_and_indexes(manager: MemoryManager) -> None:
    sess = await manager.start_session(source="test", label="flow")
    turn = await manager.add_turn(
        session_id=sess.id, role="user", content="recordame que mañana hay reunión"
    )
    # Stored ciphertext is not the plaintext.
    assert "reunión" not in turn.content_encrypted
    # Decryption via manager works.
    assert manager.decrypt_turn(turn) == "recordame que mañana hay reunión"


async def test_recall_returns_seeded_hit(manager: MemoryManager) -> None:
    sess = await manager.start_session()
    seeded = [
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
    for s in seeded:
        await manager.add_turn(session_id=sess.id, role="user", content=s)

    hits = await manager.recall("compra leche el viernes", k=3)
    assert hits, "expected at least one hit"
    assert hits[0].text == "compra leche el viernes"
    assert hits[0].session_id == sess.id


async def test_get_context_slice_is_chronological(manager: MemoryManager) -> None:
    sess = await manager.start_session()
    for i in range(5):
        await manager.add_turn(session_id=sess.id, role="user", content=f"msg {i}")

    slice_ = await manager.get_context_slice(sess.id, max_turns=3)
    assert [text for _, text in slice_] == ["msg 2", "msg 3", "msg 4"]


async def test_facts_upsert_and_get(manager: MemoryManager) -> None:
    await manager.upsert_fact("favorite_language", "español")
    assert await manager.get_fact("favorite_language") == "español"
    await manager.upsert_fact("favorite_language", "spanish/english")
    assert await manager.get_fact("favorite_language") == "spanish/english"


async def test_audit_stores_hashes_not_payload(manager: MemoryManager) -> None:
    log = await manager.audit(
        kind="cloud_egress",
        provider="openrouter",
        sensitivity="personal-sensitive",
        consent="session",
        payload="contenido sensible que NO debe quedar en el log",
        response="respuesta del modelo",
    )
    assert log.payload_hash is not None
    assert "sensible" not in log.payload_hash
    assert log.response_hash is not None
    assert log.detail is None


async def test_raw_sqlite_file_does_not_contain_plaintext(
    manager: MemoryManager, db_path: Path
) -> None:
    """Exit criterion: encrypted fields are unreadable in the raw SQLite file."""
    sess = await manager.start_session()
    secret = "PIN bancario 7321 que jamas debe filtrarse"
    await manager.add_turn(session_id=sess.id, role="user", content=secret)
    # ASYNC240 nudges us toward async file IO, but for a one-shot test this is
    # fine — the file isn't being written concurrently.
    raw = await asyncio.to_thread(db_path.read_bytes)
    assert secret.encode("utf-8") not in raw
