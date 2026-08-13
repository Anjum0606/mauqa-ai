"""
WhatsApp webhook — employer job-posting intake.

Text-only replies, always inside the 24-hour customer-service window opened
by the employer's own inbound message, never a template message (see
app/services/whatsapp.py's send_text_message). Meta's Cloud API webhook
retries on a slow/failed response, so every inbound message is de-duplicated
by its WhatsApp message id (wamid) via chat_messages.client_msg_id — a
retry replays the same stored AI reply instead of re-running OpenAI/STT and
re-charging the employer's post quota.

Known limitation: this processes each message synchronously within the
webhook request (OpenAI + STT can take a few seconds). There's no queue in
front of it — Celery isn't wired up anywhere in this codebase yet (see
app/services/subscriptions.py's docstring) — so a slow turn risks Meta's
delivery timeout and a retry. Fine at pilot volume; revisit if this becomes
a real bottleneck.
"""

from __future__ import annotations

import re

import structlog
from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.chat import ChatMessage, ChatSession
from app.models.enums import SenderType, SessionType, UserType
from app.models.user import User
from app.services import stt, whatsapp
from app.services.employer_chatbot import EmployerChatbotService

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])

# One instance, reused across requests — same rationale as routes/chat.py's
# _chatbot_service (holds only an OpenAI client + settings, no per-request
# state). Swappable in tests via get_employer_chatbot_service's override.
_employer_chatbot = EmployerChatbotService()


def get_employer_chatbot_service() -> EmployerChatbotService:
    return _employer_chatbot


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Each inbound message opens its own session (see receive_webhook), so
    this hands out the sessionmaker itself rather than one session —
    overridden in tests to swap in a fake sessionmaker."""
    return AsyncSessionLocal

FALLBACK_VOICE_UNCLEAR = "معذرت، آواز واضح نہیں سنائی دی۔ براہ کرم ٹائپ کر کے بتائیں۔"
FALLBACK_UNSUPPORTED_TYPE = "معذرت، صرف تحریر یا وائس نوٹ بھیجیں۔"

# WhatsApp sends Pakistani numbers as "92XXXXXXXXXX" (no leading +).
_PK_WA_ID_PATTERN = re.compile(r"^92\d{10}$")


def _wa_id_to_e164(wa_id: str) -> str | None:
    if not _PK_WA_ID_PATTERN.match(wa_id):
        return None
    return f"+{wa_id}"


def _iter_incoming_messages(payload: dict) -> list[tuple[str, dict]]:
    """Flattens entry -> changes -> value -> messages into (wa_id, message)
    pairs. A "changes" entry with no "messages" key is a status callback
    (delivered/read) rather than an inbound message, and is skipped."""
    result: list[tuple[str, dict]] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            messages = value.get("messages") or []
            for message in messages:
                result.append((str(message.get("from", "")), message))
    return result


@router.get("/webhook")
async def verify_webhook(
    hub_mode: str = Query(alias="hub.mode", default=""),
    hub_verify_token: str = Query(alias="hub.verify_token", default=""),
    hub_challenge: str = Query(alias="hub.challenge", default=""),
) -> PlainTextResponse:
    if hub_mode == "subscribe" and hub_verify_token == settings.WHATSAPP_VERIFY_TOKEN:
        return PlainTextResponse(hub_challenge)
    return PlainTextResponse("forbidden", status_code=status.HTTP_403_FORBIDDEN)


async def _get_or_create_employer(db: AsyncSession, phone_number: str) -> User:
    """Only sets user_type=EMPLOYER on a brand-new user. An existing user
    (e.g. already a WORKER from the in-app onboarding) keeps their current
    user_type — create_job_listing's employer check is what actually gates
    posting, not this lookup."""
    stmt = select(User).where(User.phone_number == phone_number)
    user = (await db.execute(stmt)).scalars().first()
    if user is not None:
        return user

    user = User(phone_number=phone_number, user_type=UserType.EMPLOYER)
    try:
        async with db.begin_nested():
            db.add(user)
    except IntegrityError:
        logger.info("whatsapp.user_create_race", phone_number=phone_number)
        user = (await db.execute(stmt)).scalars().first()
        if user is None:
            raise
    await db.flush()
    return user


async def _get_or_create_session(db: AsyncSession, user: User) -> ChatSession:
    """A user may only have one active chat_sessions row at a time
    (uq_sessions_one_active), shared across the in-app assistant and this
    WhatsApp flow — so any other active session is ended before a
    whatsapp_job_post one starts."""
    active_stmt = select(ChatSession).where(
        ChatSession.user_id == user.id, ChatSession.is_active.is_(True)
    )
    session = (await db.execute(active_stmt)).scalars().first()
    if session is not None and session.session_type == SessionType.WHATSAPP_JOB_POST:
        return session

    if session is not None:
        session.is_active = False

    session = ChatSession(user_id=user.id, session_type=SessionType.WHATSAPP_JOB_POST)
    try:
        async with db.begin_nested():
            db.add(session)
    except IntegrityError:
        logger.info("whatsapp.session_create_race", user_id=str(user.id))
        session = (await db.execute(active_stmt)).scalars().first()
        if session is None:
            raise
        return session
    await db.flush()
    return session


async def _already_replied(db: AsyncSession, wamid: str) -> ChatMessage | None:
    dup_stmt = select(ChatMessage).where(ChatMessage.client_msg_id == wamid)
    duplicate = (await db.execute(dup_stmt)).scalars().first()
    if duplicate is None:
        return None

    reply_stmt = (
        select(ChatMessage)
        .where(
            ChatMessage.session_id == duplicate.session_id,
            ChatMessage.sender_type == SenderType.AI,
            ChatMessage.created_at > duplicate.created_at,
        )
        .order_by(ChatMessage.created_at.asc())
        .limit(1)
    )
    return (await db.execute(reply_stmt)).scalars().first()


async def _resolve_message_text(message: dict) -> str | None:
    """Returns the text to hand the chatbot, or None if there's nothing
    usable (transcription failed, or an unsupported message type)."""
    msg_type = message.get("type")

    if msg_type == "text":
        return str(message.get("text", {}).get("body", "")).strip() or None

    if msg_type in ("audio", "voice"):
        media = message.get(msg_type, {})
        media_id = media.get("id")
        if not media_id:
            return None
        media_url = await whatsapp.get_media_url(media_id)
        audio_bytes = await whatsapp.download_media(media_url)
        return await stt.transcribe(audio_bytes)

    return None


async def _handle_message(
    db: AsyncSession, wa_id: str, message: dict, chatbot: EmployerChatbotService
) -> None:
    phone_number = _wa_id_to_e164(wa_id)
    if phone_number is None:
        logger.warning("whatsapp.unrecognized_wa_id", wa_id=wa_id)
        return

    wamid = message.get("id", "")
    if wamid:
        existing_reply = await _already_replied(db, wamid)
        if existing_reply is not None:
            await whatsapp.send_text_message(wa_id, existing_reply.content_text or "")
            return

    user = await _get_or_create_employer(db, phone_number)
    session = await _get_or_create_session(db, user)

    msg_type = message.get("type")
    text = await _resolve_message_text(message)

    if text is None:
        fallback = FALLBACK_VOICE_UNCLEAR if msg_type in ("audio", "voice") else FALLBACK_UNSUPPORTED_TYPE
        await whatsapp.send_text_message(wa_id, fallback)
        return

    response = await chatbot.send(db, user, session, text, client_msg_id=wamid or None)
    await whatsapp.send_text_message(wa_id, response.reply)


@router.post("/webhook")
async def receive_webhook(
    request: Request,
    session_factory: async_sessionmaker[AsyncSession] = Depends(get_session_factory),
    chatbot: EmployerChatbotService = Depends(get_employer_chatbot_service),
) -> JSONResponse:
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not whatsapp.verify_signature(raw_body, signature):
        logger.warning("whatsapp.bad_signature")
        return JSONResponse({"status": "forbidden"}, status_code=status.HTTP_403_FORBIDDEN)

    payload = await request.json()

    for wa_id, message in _iter_incoming_messages(payload):
        # Each message gets its own session/commit so one bad message can't
        # roll back another's already-sent WhatsApp reply.
        async with session_factory() as db:
            try:
                await _handle_message(db, wa_id, message, chatbot)
                await db.commit()
            except Exception:
                await db.rollback()
                logger.exception("whatsapp.message_handling_failed", wa_id=wa_id)

    # Always 200 once the signature checks out — a non-2xx here makes Meta
    # retry the whole batch, including messages already handled above.
    return JSONResponse({"status": "ok"})
