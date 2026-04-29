"""Persistent memory: structured (SQLite) + vector (LanceDB) + at-rest crypto."""

from jarvis_core.memory.crypto import MemoryCipher, derive_fernet_key
from jarvis_core.memory.db import init_db, make_engine, make_sessionmaker
from jarvis_core.memory.manager import MemoryManager, RecallHit
from jarvis_core.memory.models import (
    AuditLog,
    Base,
    Device,
    Fact,
    Session,
    ToolCall,
    Turn,
)
from jarvis_core.memory.vector import Embedder, LanceVectorStore, StubEmbedder

__all__ = [
    "AuditLog",
    "Base",
    "Device",
    "Embedder",
    "Fact",
    "LanceVectorStore",
    "MemoryCipher",
    "MemoryManager",
    "RecallHit",
    "Session",
    "StubEmbedder",
    "ToolCall",
    "Turn",
    "derive_fernet_key",
    "init_db",
    "make_engine",
    "make_sessionmaker",
]
