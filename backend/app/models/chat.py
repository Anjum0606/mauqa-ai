"""Chat ORM models — `chat_sessions` and `chat_messages`."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import MessageType, SenderType, SessionType

if TYPE_CHECKING:
    from app.models.user import User


def _pg(enum_cls, name: str):
    return PGEnum(
        enum_cls,
        name=name,
        create_type=False,
        values_callable=lambda e: [m.value for m in e],
    )


class ChatSession(Base):
    __tablename__ = "chat_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    session_type: Mapped[SessionType] = mapped_column(
        _pg(SessionType, "session_type_enum"), nullable=False, default=SessionType.JOB_SEARCH
    )
    # Auto-generated one-line summary shown in the chat history list.
    title: Mapped[str | None] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="chat_sessions", lazy="raise")
    messages: Mapped[list[ChatMessage]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at",
        lazy="raise",
    )

    def __repr__(self) -> str:
        return f"<ChatSession {self.id} {self.session_type.value}>"


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    sender_type: Mapped[SenderType] = mapped_column(
        _pg(SenderType, "sender_type_enum"), nullable=False
    )
    message_type: Mapped[MessageType] = mapped_column(
        _pg(MessageType, "message_type_enum"), nullable=False, default=MessageType.TEXT
    )

    content_text: Mapped[str | None] = mapped_column(Text)
    content_voice_url: Mapped[str | None] = mapped_column(Text)
    voice_duration_ms: Mapped[int | None] = mapped_column(Integer)

    # Job cards, quick replies, tool-call results:
    # {"job_ids": [...], "quick_replies": ["ہاں", "نہیں"], "tool": "search_jobs"}
    message_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )

    # Client-generated UUID so a message queued offline and synced twice
    # doesn't appear twice in the thread.
    client_msg_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    tokens_used: Mapped[int | None] = mapped_column(Integer)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    session: Mapped[ChatSession] = relationship(back_populates="messages", lazy="raise")

    @property
    def is_from_ai(self) -> bool:
        return self.sender_type == SenderType.AI

    def __repr__(self) -> str:
        preview = (self.content_text or "")[:30]
        return f"<ChatMessage {self.sender_type.value}: {preview!r}>"
