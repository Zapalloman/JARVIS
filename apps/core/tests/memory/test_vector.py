"""Vector store: add → search returns the seeded row, payload comes back decrypted."""

from __future__ import annotations

from datetime import UTC, datetime

from jarvis_core.memory.vector import LanceVectorStore, StubEmbedder


def test_stub_embedder_deterministic() -> None:
    e = StubEmbedder()
    a = e.embed("hola mundo")
    b = e.embed("hola mundo")
    c = e.embed("otra cosa")
    assert a == b
    assert a != c
    assert len(a) == e.dim
    assert all(-1.0 <= v < 1.0 for v in a)


async def test_add_and_search(vector_store: LanceVectorStore) -> None:
    now = datetime.now(UTC).isoformat()
    docs = [
        ("t1", "el sol brilla en Santiago"),
        ("t2", "lluvia torrencial en Valdivia"),
        ("t3", "el río Mapocho cruza Santiago"),
    ]
    for tid, text in docs:
        await vector_store.add(id=tid, text=text, session_id="sess1", role="user", created_at=now)

    assert await vector_store.count() == 3

    # The stub embedder is hash-based, so semantic similarity won't work; we
    # search for the exact same text and expect that row to come back first.
    hits = await vector_store.search("el sol brilla en Santiago", k=3)
    assert hits, "expected at least one hit"
    assert hits[0].id == "t1"
    assert hits[0].text == "el sol brilla en Santiago"  # decrypted


async def test_payload_is_encrypted_on_disk(
    vector_store: LanceVectorStore, lancedb_path: object
) -> None:
    """Sanity: the raw stored payload is ciphertext, not the plaintext."""
    import lancedb  # local: avoid loading at module import for unrelated tests

    secret = "número de tarjeta 4111-1111-1111-1111"
    await vector_store.add(
        id="t1",
        text=secret,
        session_id="s",
        role="user",
        created_at=datetime.now(UTC).isoformat(),
    )
    db = lancedb.connect(lancedb_path)
    tbl = db.open_table("memory_chunks")
    arrow = tbl.to_arrow()
    payloads = arrow.column("payload_encrypted").to_pylist()
    assert payloads, "no rows written"
    assert all(secret not in p for p in payloads)
