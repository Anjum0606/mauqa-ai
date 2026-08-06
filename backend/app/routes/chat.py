"""Chat routes: session create, send message, list sessions, get messages,
WebSocket streaming."""

from __future__ import annotations

import uuid
from datetime import datetime

import redis.asyncio as aioredis
import structlog
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import decode_access_token, get_current_user, get_redis, is_blacklisted
from app.models.chat import ChatMessage, ChatSession
from app.models.enums import SenderType
from app.models.user import User
from app.schemas.chat import (
    ChatMessageCreate,
    ChatMessageRead,
    ChatSendResponse,
    ChatSessionCreate,
    ChatSessionRead,
    JobCardOut,
)
from app.services.chatbot import ChatbotService

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])

ERROR_SESSION_NOT_FOUND = {
    "error": "session_not_found",
    "message_urdu": "چیٹ سیشن نہیں ملا۔",
    "message_english": "Chat session not found.",
}
ERROR_NOT_YOUR_SESSION = {
    "error": "forbidden",
    "message_urdu": "آپ کو اجازت نہیں ہے۔",
    "message_english": "You don't have permission to do this.",
}
ERROR_SESSION_ENDED = {
    "error": "session_ended",
    "message_urdu": "یہ سیشن ختم ہو چکا ہے۔",
    "message_english": "This chat session has ended.",
}

_MESSAGES_LIMIT_MAX = 200

# One client, reused across requests — ChatbotService only holds an OpenAI
# client and settings, no per-request state (see its own docstring).
_chatbot_service = ChatbotService()


def get_chatbot_service() -> ChatbotService:
    return _chatbot_service


def _ensure_owns_session(session: ChatSession, current_user: User) -> None:
    if session.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_NOT_YOUR_SESSION)


async def _get_session_or_404(db: AsyncSession, session_id: uuid.UUID) -> ChatSession:
    session = await db.get(ChatSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=ERROR_SESSION_NOT_FOUND)
    return session


def _chat_response_to_schema(result) -> ChatSendResponse:
    return ChatSendResponse(
        reply=result.reply,
        job_cards=[
            JobCardOut(
                job_id=card.job_id,
                title_urdu=card.title_urdu,
                salary_label_urdu=card.salary_label_urdu,
                location_city=card.location_city,
                match_score=card.match_score,
                match_reason=card.match_reason,
                employer_rating=card.employer_rating,
                employer_review_count=card.employer_review_count,
            )
            for card in result.job_cards
        ],
        quick_replies=result.quick_replies,
        tokens_used=result.tokens_used,
    )


def _replayed_message_to_schema(message: ChatMessage) -> ChatSendResponse:
    # A replayed duplicate can't reconstruct full job cards: chatbot.py only
    # persists job_ids in message_metadata, not the score/reason that went
    # with them, so job_cards comes back empty here. quick_replies survives.
    return ChatSendResponse(
        reply=message.content_text or "",
        job_cards=[],
        quick_replies=list(message.message_metadata.get("quick_replies", [])),
        tokens_used=message.tokens_used or 0,
    )


async def _find_ai_reply_after(db: AsyncSession, session_id: uuid.UUID, after: datetime) -> ChatMessage | None:
    stmt = (
        select(ChatMessage)
        .where(
            ChatMessage.session_id == session_id,
            ChatMessage.sender_type == SenderType.AI,
            ChatMessage.created_at > after,
        )
        .order_by(ChatMessage.created_at.asc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalars().first()


@router.post("/sessions", response_model=ChatSessionRead)
async def create_session(
    body: ChatSessionCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ChatSessionRead:
    """200, not 201 — a user may only have one active session at a time
    (uq_sessions_one_active), so a repeat call returns the existing one
    instead of erroring."""
    active_stmt = select(ChatSession).where(
        ChatSession.user_id == current_user.id, ChatSession.is_active.is_(True)
    )
    existing = (await db.execute(active_stmt)).scalars().first()
    if existing is not None:
        return ChatSessionRead.model_validate(existing)

    session = ChatSession(user_id=current_user.id, session_type=body.session_type)
    try:
        async with db.begin_nested():
            db.add(session)
    except IntegrityError:
        existing = (await db.execute(active_stmt)).scalars().first()
        if existing is None:
            raise
        return ChatSessionRead.model_validate(existing)

    await db.flush()
    return ChatSessionRead.model_validate(session)


@router.get("/sessions", response_model=list[ChatSessionRead])
async def list_sessions(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ChatSessionRead]:
    stmt = (
        select(ChatSession)
        .where(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
    )
    sessions = (await db.execute(stmt)).scalars().all()
    return [ChatSessionRead.model_validate(s) for s in sessions]


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageRead])
async def get_messages(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    limit: int = Query(default=50, ge=1, le=_MESSAGES_LIMIT_MAX),
    offset: int = Query(default=0, ge=0),
) -> list[ChatMessageRead]:
    session = await _get_session_or_404(db, session_id)
    _ensure_owns_session(session, current_user)

    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc())
        .limit(limit)
        .offset(offset)
    )
    messages = (await db.execute(stmt)).scalars().all()
    return [ChatMessageRead.model_validate(m) for m in messages]


@router.post("/sessions/{session_id}/messages", response_model=ChatSendResponse)
async def send_message(
    session_id: uuid.UUID,
    body: ChatMessageCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    chatbot: ChatbotService = Depends(get_chatbot_service),
) -> ChatSendResponse:
    session = await _get_session_or_404(db, session_id)
    _ensure_owns_session(session, current_user)
    if not session.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=ERROR_SESSION_ENDED)

    if body.client_msg_id:
        dup_stmt = select(ChatMessage).where(ChatMessage.client_msg_id == body.client_msg_id)
        duplicate = (await db.execute(dup_stmt)).scalars().first()
        if duplicate is not None:
            reply = await _find_ai_reply_after(db, session_id, duplicate.created_at)
            if reply is not None:
                return _replayed_message_to_schema(reply)

    result = await chatbot.send(db, current_user, session, body.content_text, client_msg_id=body.client_msg_id)
    return _chat_response_to_schema(result)


# ============================================================================
# WebSocket streaming
# ============================================================================


async def _authenticate_websocket(token: str, db: AsyncSession, redis: aioredis.Redis) -> User | None:
    try:
        payload = decode_access_token(token)
    except HTTPException:
        return None
    if await is_blacklisted(redis, payload.jti):
        return None
    user = await db.get(User, payload.user_id)
    if user is None or user.is_banned:
        return None
    return user


@router.websocket("/sessions/{session_id}/stream")
async def stream_chat(
    websocket: WebSocket,
    session_id: uuid.UUID,
    token: str = Query(...),
    db: AsyncSession = Depends(get_db),
    redis: aioredis.Redis = Depends(get_redis),
    chatbot: ChatbotService = Depends(get_chatbot_service),
) -> None:
    """
    Streams chatbot.py's reply token-by-token as {"type": "chunk", "text": ...}
    frames, then {"type": "done"}. Auth is a `token` query param (the same
    app JWT used elsewhere) rather than a header, since browser/React Native
    WebSocket clients can't reliably set custom headers on the handshake.

    Each turn is committed as soon as it completes, not just flushed — an
    ungraceful disconnect mid-connection must not roll back turns the user
    already saw, since the request-scoped session stays open for the whole
    connection, not per message.
    """
    user = await _authenticate_websocket(token, db, redis)
    if user is None:
        await websocket.close(code=4401)
        return

    session = await db.get(ChatSession, session_id)
    if session is None or session.user_id != user.id:
        await websocket.close(code=4404)
        return

    await websocket.accept()
    try:
        while True:
            data = await websocket.receive_json()
            content_text = str(data.get("content_text", "")).strip()
            if not content_text:
                continue

            try:
                async for chunk in chatbot.stream(db, user, session, content_text):
                    await websocket.send_json({"type": "chunk", "text": chunk})
                await db.commit()
                await websocket.send_json({"type": "done"})
            except WebSocketDisconnect:
                raise
            except Exception:
                logger.exception("chat.ws_turn_failed", user_id=str(user.id), session_id=str(session_id))
                await db.rollback()
                await websocket.send_json({"type": "error"})
    except WebSocketDisconnect:
        logger.info("chat.ws_disconnected", user_id=str(user.id), session_id=str(session_id))
