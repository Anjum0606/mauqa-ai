"""
Employer job-posting conversation, for the WhatsApp intake channel
(app/routes/whatsapp.py).

ChatbotService (chatbot.py) is entirely worker-facing — its system prompt
and tools (search_jobs, create_profile, apply_job, get_skill_advice) have
no concept of an employer posting a job. Rather than bolting a second
persona onto that already-large class, this is a sibling service that
mirrors its turn-based shape (persist the user's message, call OpenAI with
a tool, run the tool, persist the reply) with its own employer-focused
system prompt and a single post_job tool.

Storage is shared with the worker chatbot: same chat_sessions /
chat_messages tables, session_type='whatsapp_job_post' distinguishing
these rows (see app/models/enums.py's SessionType).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

import structlog
from fastapi import HTTPException
from openai import AsyncOpenAI, APIConnectionError, APITimeoutError, RateLimitError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.models.chat import ChatMessage, ChatSession
from app.models.enums import JobType, MessageType, SalaryType, SenderType
from app.models.user import User
from app.schemas.job import JobCreate
from app.services.jobs import ERROR_NOT_AN_EMPLOYER, create_job_listing
from app.services.subscriptions import (
    ERROR_POST_QUOTA_EXCEEDED,
    enforce_post_quota,
    increment_posts_used,
)

logger = structlog.get_logger(__name__)

SYSTEM_PROMPT_EMPLOYER = """You are Mauqa's job-posting assistant, talking to an employer \
over WhatsApp — a shopkeeper, contractor, or household looking to hire in Pakistan.

LANGUAGE: Always reply in the same language and script the employer just wrote in \
(Urdu script, Roman Urdu, or English) and match their register.

LENGTH: Keep replies short — a WhatsApp message, not an email. Ask for ONE missing \
detail at a time rather than listing everything you still need.

GOAL: Collect enough to post the job — a short title, a description of the work, a \
category (e.g. driver, labour, maid, electrician), a job type, a salary range, and the \
city. Call post_job as soon as you have all of these; don't ask for anything not listed \
here (no CNIC, no bank details, no ID of any kind).

HARD RULES:
- Never invent or guess a field the employer hasn't told you — ask instead.
- Never promise how many applicants they'll get or how fast the job will fill.
- If post_job reports the monthly posting limit was reached, say so plainly and do not \
retry — do not suggest a workaround."""

FALLBACK_ERROR_REPLY = "معذرت، ابھی جواب دینے میں مسئلہ ہو رہا ہے۔ تھوڑی دیر بعد دوبارہ کوشش کریں۔"
FALLBACK_EMPTY_REPLY = "معذرت، سمجھ نہیں آیا۔ ذرا دوبارہ بتائیں؟"
FALLBACK_UNKNOWN_TOOL = "معذرت، یہ درخواست سمجھ نہیں آئی۔"
FALLBACK_INVALID_JOB_DETAILS = "معذرت، کچھ تفصیلات درست نہیں لگتیں۔ دوبارہ بتائیں؟"

TOOLS_EMPLOYER = [
    {
        "type": "function",
        "function": {
            "name": "post_job",
            "description": (
                "Post a new job listing once the employer has given a title, "
                "description, category, job type, salary range, and city. Only "
                "call this once every required field is known."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title_urdu": {"type": "string", "description": "Short Urdu job title."},
                    "description_urdu": {
                        "type": "string",
                        "description": "Urdu description of the work/duties.",
                    },
                    "category": {
                        "type": "string",
                        "description": "Short category, e.g. 'driver', 'labour', 'maid', 'electrician'.",
                    },
                    "job_type": {"type": "string", "enum": [t.value for t in JobType]},
                    "salary_min": {"type": "number", "description": "Minimum salary in PKR."},
                    "salary_max": {"type": "number", "description": "Maximum salary in PKR."},
                    "salary_type": {
                        "type": "string",
                        "enum": [t.value for t in SalaryType],
                        "description": "Defaults to monthly if not mentioned.",
                    },
                    "location_city": {"type": "string", "description": "City where the job is located."},
                    "required_experience_years": {
                        "type": "integer",
                        "description": "Years of experience required, if any. Defaults to 0.",
                    },
                },
                "required": [
                    "title_urdu",
                    "description_urdu",
                    "category",
                    "job_type",
                    "salary_min",
                    "salary_max",
                    "location_city",
                ],
            },
        },
    },
]

_RETRYABLE_OPENAI_ERRORS = (RateLimitError, APITimeoutError, APIConnectionError)


@dataclass(slots=True)
class EmployerChatResponse:
    reply: str
    tokens_used: int = 0
    job_posted_id: uuid.UUID | None = None


class EmployerChatbotService:
    """Stateless aside from the OpenAI client — all conversation state lives
    in the DB (chat_sessions / chat_messages), passed in on every call."""

    def __init__(self) -> None:
        self._client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        self._model = settings.OPENAI_MODEL

    def build_messages(self, session_history: list[ChatMessage], user_message: str) -> list[dict]:
        messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT_EMPLOYER}]

        recent = session_history[-settings.CHAT_CONTEXT_MESSAGES :]
        for msg in recent:
            if msg.sender_type == SenderType.SYSTEM or not msg.content_text:
                continue
            role = "assistant" if msg.sender_type == SenderType.AI else "user"
            messages.append({"role": role, "content": msg.content_text})

        messages.append({"role": "user", "content": user_message})
        return messages

    async def _load_recent_history(self, db: AsyncSession, session_id: uuid.UUID) -> list[ChatMessage]:
        stmt = (
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(settings.CHAT_CONTEXT_MESSAGES)
        )
        rows = (await db.execute(stmt)).scalars().all()
        return list(reversed(rows))

    def _new_message(
        self,
        session: ChatSession,
        user: User,
        sender_type: SenderType,
        message_type: MessageType,
        content_text: str,
        *,
        tokens_used: int | None = None,
        client_msg_id: str | None = None,
    ) -> ChatMessage:
        return ChatMessage(
            session_id=session.id,
            user_id=user.id,
            sender_type=sender_type,
            message_type=message_type,
            content_text=content_text,
            tokens_used=tokens_used,
            client_msg_id=client_msg_id,
        )

    @retry(
        retry=retry_if_exception_type(_RETRYABLE_OPENAI_ERRORS),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def _create_completion(self, *, messages: list[dict]):
        return await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            tools=TOOLS_EMPLOYER,
            max_tokens=settings.OPENAI_MAX_TOKENS,
        )

    async def send(
        self,
        db: AsyncSession,
        employer: User,
        session: ChatSession,
        user_message: str,
        *,
        client_msg_id: str | None = None,
    ) -> EmployerChatResponse:
        try:
            history = await self._load_recent_history(db, session.id)
            messages = self.build_messages(history, user_message)
            db.add(
                self._new_message(
                    session,
                    employer,
                    SenderType.USER,
                    MessageType.TEXT,
                    user_message,
                    client_msg_id=client_msg_id,
                )
            )

            completion = await self._create_completion(messages=messages)
            tokens_used = completion.usage.total_tokens if completion.usage else 0
            choice = completion.choices[0].message

            job_posted_id: uuid.UUID | None = None

            if choice.tool_calls:
                tool_messages, job_posted_id = await self._run_tool_calls(
                    choice.tool_calls, db, employer
                )
                messages.append(choice.model_dump(exclude_none=True))
                messages.extend(tool_messages)

                followup = await self._create_completion(messages=messages)
                tokens_used += followup.usage.total_tokens if followup.usage else 0
                reply = followup.choices[0].message.content or FALLBACK_EMPTY_REPLY
            else:
                reply = choice.content or FALLBACK_EMPTY_REPLY

            db.add(
                self._new_message(
                    session, employer, SenderType.AI, MessageType.TEXT, reply, tokens_used=tokens_used
                )
            )
            await db.flush()

            return EmployerChatResponse(reply=reply, tokens_used=tokens_used, job_posted_id=job_posted_id)

        except Exception:
            logger.exception(
                "employer_chatbot.send_failed", user_id=str(employer.id), session_id=str(session.id)
            )
            return await self._fallback_response(db, session, employer)

    async def _fallback_response(
        self, db: AsyncSession, session: ChatSession, employer: User
    ) -> EmployerChatResponse:
        try:
            db.add(self._new_message(session, employer, SenderType.AI, MessageType.ERROR, FALLBACK_ERROR_REPLY))
            await db.flush()
        except Exception:
            logger.exception(
                "employer_chatbot.fallback_persist_failed",
                user_id=str(employer.id),
                session_id=str(session.id),
            )
        return EmployerChatResponse(reply=FALLBACK_ERROR_REPLY)

    async def _run_tool_calls(
        self, tool_calls, db: AsyncSession, employer: User
    ) -> tuple[list[dict], uuid.UUID | None]:
        tool_messages: list[dict] = []
        job_posted_id: uuid.UUID | None = None

        for call in tool_calls:
            name = call.function.name
            try:
                args = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                logger.warning("employer_chatbot.tool_bad_arguments", tool=name, raw=call.function.arguments)
                args = {}
            else:
                logger.info("employer_chatbot.tool_call", tool=name, user_id=str(employer.id), args=args)

            if name == "post_job":
                result_text, job_posted_id = await self._tool_post_job(db, employer, args)
            else:
                logger.warning("employer_chatbot.unknown_tool", tool=name)
                result_text = FALLBACK_UNKNOWN_TOOL

            tool_messages.append({"role": "tool", "tool_call_id": call.id, "content": result_text})

        return tool_messages, job_posted_id

    async def _tool_post_job(
        self, db: AsyncSession, employer: User, args: dict
    ) -> tuple[str, uuid.UUID | None]:
        try:
            job_data = JobCreate(
                title_urdu=args["title_urdu"],
                description_urdu=args["description_urdu"],
                category=args["category"],
                job_type=JobType(args["job_type"]),
                salary_min=args["salary_min"],
                salary_max=args["salary_max"],
                salary_type=SalaryType(args["salary_type"]) if args.get("salary_type") else SalaryType.MONTHLY,
                location_city=args["location_city"],
                required_experience_years=args.get("required_experience_years") or 0,
            )
        except (KeyError, ValueError, ValidationError):
            logger.warning("employer_chatbot.post_job_bad_args", args=args)
            return FALLBACK_INVALID_JOB_DETAILS, None

        try:
            subscription = await enforce_post_quota(db, employer)
        except HTTPException:
            # enforce_post_quota raises HTTPException(403) on a used-up quota —
            # caught here (not left to propagate) so the employer gets this
            # specific Urdu message as the assistant's reply, not the generic
            # fallback error from send()'s outer except. Anything other than
            # HTTPException (a real DB/connection error) is left to propagate.
            return ERROR_POST_QUOTA_EXCEEDED["message_urdu"], None

        try:
            job = await create_job_listing(db, employer, job_data)
        except HTTPException:
            logger.warning("employer_chatbot.post_job_rejected", user_id=str(employer.id))
            return ERROR_NOT_AN_EMPLOYER["message_urdu"], None

        await increment_posts_used(db, subscription)
        return f"نوکری پوسٹ ہو گئی: {job.title_urdu}", job.id
