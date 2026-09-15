"""SQLAlchemy 2.0 declarative models for the structured memory store.

Encryption note: fields suffixed `_encrypted` hold Fernet ciphertext (urlsafe
base64). The `MemoryManager` is responsible for encrypting before insert and
decrypting on read — these models stay schema-only and do not auto-decrypt,
so a raw DB dump never leaks plaintext.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

if TYPE_CHECKING:
    pass


def _uuid7_str() -> str:
    """UUID4 as plain string (UUIDv7 would sort by time but stdlib doesn't ship it)."""
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Common declarative base."""


class Session(Base):
    """A conversational session — a span of related turns."""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid7_str)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(
        String(32), default="cli", nullable=False
    )  # cli | host-voice | mobile | api | demo
    label: Mapped[str | None] = mapped_column(String(200), nullable=True)

    turns: Mapped[list[Turn]] = relationship(
        back_populates="session", cascade="all, delete-orphan", order_by="Turn.created_at"
    )
    tool_calls: Mapped[list[ToolCall]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class Turn(Base):
    """One user/assistant/tool message inside a session.

    `content_encrypted` is Fernet ciphertext over the original UTF-8 content.
    """

    __tablename__ = "turns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid7_str)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # role ∈ {user, assistant, tool, system}
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )

    session: Mapped[Session] = relationship(back_populates="turns")


class Fact(Base):
    """A long-lived piece of knowledge ('user lives in Chile').

    `value_encrypted` is Fernet ciphertext. `key` and `scope` stay plaintext so
    we can index/query them; never put sensitive content in the key.
    """

    __tablename__ = "facts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid7_str)
    key: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    value_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str] = mapped_column(
        String(32), default="user", nullable=False
    )  # user | system | session | device
    source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
    )


# Migration 1: only the new preference namespace is unique. Legacy facts are
# preserved byte-for-byte, including any historical duplicate keys.
PREFERENCE_INDEX = Index(
    "uq_facts_preference_v1",
    Fact.scope,
    Fact.key,
    unique=True,
    sqlite_where=Fact.scope.like("preference:%"),
)


class AuditLog(Base):
    """Append-only log of sensitive events (cloud egress, tool calls, consent).

    Per ADR 0004 we store hashes of payloads, not the payloads themselves, so
    the audit log itself is not a re-identification vector.
    """

    __tablename__ = "audit_log"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid7_str)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sensitivity: Mapped[str | None] = mapped_column(String(32), nullable=True)
    consent: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    response_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )


class ToolCall(Base):
    """Record of a tool invocation. Args/result stored as JSON strings."""

    __tablename__ = "tool_calls"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid7_str)
    session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    args_json: Mapped[str] = mapped_column(Text, nullable=False)
    result_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), default="ok", nullable=False
    )  # ok | error | denied | pending-consent
    duration_ms: Mapped[int | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )

    session: Mapped[Session | None] = relationship(back_populates="tool_calls")


class Device(Base):
    """A paired device (host PC, mobile, raspberry, USB-extender)."""

    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid7_str)
    name: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)  # host | mobile | raspberry | usb
    public_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    paired_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=func.now(), nullable=False
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    capabilities_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class EpisodicReceipt(Base):
    """Completed derived-index writes; missing rows are a durable retry queue."""

    __tablename__ = "episodic_receipts"

    index_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    turn_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("turns.id", ondelete="CASCADE"),
        primary_key=True,
    )
    chunks: Mapped[int] = mapped_column(nullable=False)
