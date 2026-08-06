"""Pydantic schemas for the chat resource — mirrors app/models/chat.py and
app/services/chatbot.py's ChatResponse/JobCard dataclasses."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.enums import MessageType, SenderType, SessionType
from app.schemas.base import ORMModel


class ChatSessionCreate(BaseModel):
    session_type: SessionType = SessionType.JOB_SEARCH


class ChatSessionRead(ORMModel):
    id: uuid.UUID
    user_id: uuid.UUID
    session_type: SessionType
    title: str | None
    is_active: bool
    created_at: datetime
    ended_at: datetime | None


class ChatMessageCreate(BaseModel):
    """Body for POST /chat/sessions/{id}/messages."""

    content_text: str = Field(min_length=1)
    # Client-generated, so a message queued offline and retried on 2G isn't
    # double-recorded — see chat_messages.client_msg_id.
    client_msg_id: str | None = Field(default=None, max_length=80)


class ChatMessageRead(ORMModel):
    id: uuid.UUID
    session_id: uuid.UUID
    sender_type: SenderType
    message_type: MessageType
    content_text: str | None
    content_voice_url: str | None
    voice_duration_ms: int | None
    message_metadata: dict
    created_at: datetime


class JobCardOut(BaseModel):
    job_id: uuid.UUID
    title_urdu: str
    salary_label_urdu: str
    location_city: str
    match_score: float
    match_reason: str
    employer_rating: Decimal
    employer_review_count: int


class ChatSendResponse(BaseModel):
    """Response for POST /chat/sessions/{id}/messages — mirrors ChatResponse."""

    reply: str
    job_cards: list[JobCardOut] = Field(default_factory=list)
    quick_replies: list[str] = Field(default_factory=list)
    tokens_used: int = 0
