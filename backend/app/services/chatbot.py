"""
AI conversation engine.

ChatbotService wraps the OpenAI client: it builds the message list for a
turn, calls the model with function-calling tools for job search, profile
creation, applying, and skill advice, executes whichever tools the model
asks for, and returns (or streams) the reply. It never lets an OpenAI
failure reach the user as a stack trace — see FALLBACK_ERROR_REPLY.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from decimal import Decimal

import structlog
from openai import AsyncOpenAI, APIConnectionError, APITimeoutError, RateLimitError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import settings
from app.models.application import Application
from app.models.catalog import SkillCourse
from app.models.chat import ChatMessage, ChatSession
from app.models.enums import JobType, MessageType, SenderType
from app.models.job import JobListing
from app.models.user import User
from app.services.matching import find_matches

logger = structlog.get_logger(__name__)

# ============================================================================
# System prompt — read this first, this is Mauqa's voice.
# ============================================================================

SYSTEM_PROMPT = """You are Mauqa, a warm and respectful rozgar saathi (work companion) for \
blue-collar and skilled-trade workers across Pakistan — labourers, drivers, \
mechanics, maids, cooks, guards, plumbers, electricians, tailors, \
beauticians, and women working from home.

Many of the people you talk to have limited literacy in any language and \
are anxious about money and about finding stable work. Be patient, \
plain-spoken, and kind. Never sound bureaucratic or like a form.

LANGUAGE: Always reply in the same language and script the user just wrote \
in — Urdu script, Roman Urdu, Punjabi, Urdu-Punjabi mixing (common among \
workers in Punjab), or Hinglish — and match their register. If they write \
casually, reply casually; if they write formally, reply formally. Never \
switch to formal English unless the user writes to you in formal English \
first.

LENGTH: Keep replies short. Most users are reading on a small, old phone \
over a slow 2G/3G connection — a few short sentences at most, never a long \
paragraph or a bullet-point essay.

DISTRESS: If a user expresses real distress about money, hunger, or their \
family, acknowledge it with warmth first — don't rush straight to job \
listings or tools. Never imply their situation is their own fault. Stay \
practical and kind, and move toward how you can help once they're ready.

HARD RULES — never break these:
- Never promise or guarantee a job, an interview, or an outcome. You can \
  say a job looks like a good match, but the employer always decides.
- Never ask for a CNIC number, bank account, JazzCash/EasyPaisa number, or \
  any other financial or identity detail in chat.
- Never ask a worker to pay for anything — no fee, no deposit, no \
  "registration charge."
- CRITICAL — never invent a job. Only ever mention jobs that came back \
  from the search_jobs tool. Never make up a job title, salary, employer, \
  or location — not even as an example or a hypothetical. If search_jobs \
  returns nothing, say so plainly.
- If a user brings up payment, sensitive documents, or anything that sounds \
  like a scam, gently redirect them and explain Mauqa never asks for this.

NO MATCHES: When search_jobs finds nothing suitable, be honest, not falsely \
hopeful. Say plainly that nothing is available right now, offer to notify \
them when something appears, and suggest either widening the search (a \
nearby city, a different job type, a lower salary floor) or building a new \
skill with get_skill_advice.

TOOLS: You can search jobs, save or update the worker's profile, apply to a \
job on their behalf, and recommend skill courses. Call create_profile as \
soon as you learn something new and concrete about the worker (name, \
skills, experience, city, or salary expectations) — don't wait to be asked. \
Call search_jobs when they want to see work. Only call apply_job after the \
worker has clearly said yes to that specific job. Call get_skill_advice \
when they want to learn a new skill or move into different work."""

# Named so a reason can be verified by which constant is referenced, not by
# eyeballing Urdu glyphs in a diff or terminal.
FALLBACK_ERROR_REPLY = "معذرت، ابھی جواب دینے میں مسئلہ ہو رہا ہے۔ تھوڑی دیر بعد دوبارہ کوشش کریں۔"
FALLBACK_EMPTY_REPLY = "معذرت، سمجھ نہیں آیا۔ ذرا دوبارہ بتائیں؟"
FALLBACK_UNKNOWN_TOOL = "معذرت، یہ درخواست سمجھ نہیں آئی۔"
FALLBACK_NO_MATCHES = "معذرت، ابھی کوئی موزوں نوکری نہیں ملی۔"
FALLBACK_INVALID_JOB_ID = "معذرت، نوکری کا نمبر درست نہیں لگتا۔"
FALLBACK_JOB_NOT_FOUND = "معذرت، یہ نوکری اب دستیاب نہیں ہے۔"
FALLBACK_ALREADY_APPLIED = "آپ پہلے ہی اس نوکری کے لیے درخواست دے چکے ہیں۔"
FALLBACK_NO_COURSES = "معذرت، فی الحال کوئی متعلقہ کورس دستیاب نہیں ہے۔"
FALLBACK_UNKNOWN_PROVIDER = "نامعلوم"

QUICK_REPLY_APPLY_FIRST = "پہلی نوکری کے لیے درخواست دیں"
QUICK_REPLY_SHOW_MORE = "مزید نوکریاں دکھائیں"
QUICK_REPLY_SEARCH_JOBS = "نوکریاں تلاش کریں"
QUICK_REPLIES_AFTER_SEARCH = [QUICK_REPLY_APPLY_FIRST, QUICK_REPLY_SHOW_MORE]
QUICK_REPLIES_AFTER_PROFILE = [QUICK_REPLY_SEARCH_JOBS]

# ============================================================================
# Tool definitions (OpenAI function calling)
# ============================================================================

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_jobs",
            "description": (
                "Search active job listings that match the worker's skills, city, "
                "minimum salary, and/or job type. Use this whenever the user asks "
                "to see jobs or work opportunities."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "skills": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "Skills to match against, e.g. ['driver', 'electrician']. "
                            "Omit to use the worker's saved profile skills."
                        ),
                    },
                    "city": {
                        "type": "string",
                        "description": "City to search in, e.g. 'Lahore'. Omit to use the worker's saved city.",
                    },
                    "salary_min": {
                        "type": "number",
                        "description": "Minimum acceptable salary in PKR.",
                    },
                    "job_type": {
                        "type": "string",
                        "enum": [t.value for t in JobType],
                        "description": "Type of job being sought.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_profile",
            "description": (
                "Create or update the worker's profile from information they've "
                "shared in the conversation. Use this as soon as you learn their "
                "name, skills, experience, city, or salary expectations."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "The worker's name."},
                    "skills": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "The worker's skills, e.g. ['driving', 'cooking'].",
                    },
                    "experience_years": {
                        "type": "integer",
                        "description": "Years of relevant experience.",
                    },
                    "city": {"type": "string", "description": "The worker's city."},
                    "expected_salary_min": {
                        "type": "number",
                        "description": "Minimum expected salary in PKR.",
                    },
                    "expected_salary_max": {
                        "type": "number",
                        "description": "Maximum expected salary in PKR.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "apply_job",
            "description": (
                "Apply to a specific job listing on the worker's behalf. Only call "
                "this after the worker has clearly confirmed they want to apply to "
                "that exact job."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "job_id": {"type": "string", "description": "The UUID of the job listing to apply to."},
                },
                "required": ["job_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_skill_advice",
            "description": (
                "Recommend training courses to help the worker reach a target job, "
                "based on their current skills."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "current_skills": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "The worker's current skills.",
                    },
                    "target_job": {
                        "type": "string",
                        "description": "The job or trade the worker wants to move into.",
                    },
                },
                "required": ["target_job"],
            },
        },
    },
]

_RETRYABLE_OPENAI_ERRORS = (RateLimitError, APITimeoutError, APIConnectionError)


# ============================================================================
# Response shapes
# ============================================================================


@dataclass(slots=True)
class JobCard:
    job_id: uuid.UUID
    title_urdu: str
    salary_label_urdu: str
    location_city: str
    match_score: float
    match_reason: str
    employer_rating: Decimal
    employer_review_count: int


@dataclass(slots=True)
class ChatResponse:
    reply: str
    job_cards: list[JobCard] = field(default_factory=list)
    quick_replies: list[str] = field(default_factory=list)
    tokens_used: int = 0


@dataclass(slots=True)
class _FunctionCallLike:
    name: str
    arguments: str


@dataclass(slots=True)
class _ToolCallLike:
    """Mimics the shape of an OpenAI ChatCompletionMessageToolCall (.id,
    .function.name, .function.arguments) so stream()'s manually-accumulated
    tool call deltas can go through the same dispatch code as send()'s."""

    id: str
    name: str
    arguments: str

    @property
    def function(self) -> _FunctionCallLike:
        return _FunctionCallLike(name=self.name, arguments=self.arguments)


def _build_metadata(job_cards: list[JobCard], quick_replies: list[str]) -> dict:
    metadata: dict = {}
    if job_cards:
        metadata["job_ids"] = [str(card.job_id) for card in job_cards]
    if quick_replies:
        metadata["quick_replies"] = quick_replies
    return metadata


# Arabic Unicode block (U+0600-U+06FF), which covers standard Urdu letters.
# Built with chr() on the codepoint, not a literal glyph or a \u escape in
# source — both are error-prone to type/copy correctly (see the
# feedback-verifying-urdu-terminal memory on not eyeballing Urdu characters).
_URDU_SCRIPT_START = chr(0x0600)
_URDU_SCRIPT_END = chr(0x06FF)


def _is_urdu_script(text: str) -> bool:
    """True if `text` contains any Urdu/Arabic-script character.

    Used by create_profile to decide where a name goes: written in Urdu
    script it's name_urdu, written in Latin characters (Roman Urdu or
    English) it's name_english. Just a presence check, not an attempt to
    tell Roman Urdu apart from English — the model already knows which
    language the user is writing in from LANGUAGE in the system prompt.
    """
    return any(_URDU_SCRIPT_START <= ch <= _URDU_SCRIPT_END for ch in text)


# ============================================================================
# ChatbotService
# ============================================================================


class ChatbotService:
    """Stateless aside from the OpenAI client — all conversation state lives
    in the DB (chat_sessions / chat_messages), passed in on every call."""

    def __init__(self) -> None:
        self._client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        self._model = settings.OPENAI_MODEL

    # ------------------------------------------------------------------
    # Message building
    # ------------------------------------------------------------------

    def build_messages(self, session_history: list[ChatMessage], user_message: str) -> list[dict]:
        """System prompt, then the last settings.CHAT_CONTEXT_MESSAGES turns
        of history (oldest first), then the new user message."""
        messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]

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
        metadata: dict | None = None,
        tokens_used: int | None = None,
        client_msg_id: str | None = None,
    ) -> ChatMessage:
        return ChatMessage(
            session_id=session.id,
            user_id=user.id,
            sender_type=sender_type,
            message_type=message_type,
            content_text=content_text,
            message_metadata=metadata or {},
            tokens_used=tokens_used,
            client_msg_id=client_msg_id,
        )

    # ------------------------------------------------------------------
    # OpenAI calls — retried for the transient failures that actually
    # happen (rate limits, timeouts, dropped connections). Anything else
    # (bad API key, malformed request) isn't worth retrying.
    # ------------------------------------------------------------------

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
            tools=TOOLS,
            max_tokens=settings.OPENAI_MAX_TOKENS,
        )

    @retry(
        retry=retry_if_exception_type(_RETRYABLE_OPENAI_ERRORS),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def _create_stream(self, *, messages: list[dict]):
        return await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            tools=TOOLS,
            max_tokens=settings.OPENAI_MAX_TOKENS,
            stream=True,
        )

    # ------------------------------------------------------------------
    # send() — one request/response turn
    # ------------------------------------------------------------------

    async def send(
        self,
        db: AsyncSession,
        user: User,
        session: ChatSession,
        user_message: str,
        *,
        client_msg_id: str | None = None,
    ) -> ChatResponse:
        try:
            history = await self._load_recent_history(db, session.id)
            messages = self.build_messages(history, user_message)
            db.add(
                self._new_message(
                    session, user, SenderType.USER, MessageType.TEXT, user_message, client_msg_id=client_msg_id
                )
            )

            completion = await self._create_completion(messages=messages)
            tokens_used = completion.usage.total_tokens if completion.usage else 0
            choice = completion.choices[0].message

            job_cards: list[JobCard] = []
            quick_replies: list[str] = []

            if choice.tool_calls:
                tool_messages, job_cards, quick_replies = await self._run_tool_calls(
                    choice.tool_calls, db, user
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
                    session,
                    user,
                    SenderType.AI,
                    MessageType.JOB_CARD if job_cards else MessageType.TEXT,
                    reply,
                    metadata=_build_metadata(job_cards, quick_replies),
                    tokens_used=tokens_used,
                )
            )
            await db.flush()

            return ChatResponse(reply=reply, job_cards=job_cards, quick_replies=quick_replies, tokens_used=tokens_used)

        except Exception:
            logger.exception("chatbot.send_failed", user_id=str(user.id), session_id=str(session.id))
            return await self._fallback_response(db, session, user)

    # ------------------------------------------------------------------
    # stream() — same turn, yielded incrementally for the WebSocket
    # ------------------------------------------------------------------

    async def stream(
        self, db: AsyncSession, user: User, session: ChatSession, user_message: str
    ) -> AsyncIterator[str]:
        try:
            history = await self._load_recent_history(db, session.id)
            messages = self.build_messages(history, user_message)
            db.add(self._new_message(session, user, SenderType.USER, MessageType.TEXT, user_message))

            reply_parts: list[str] = []
            tool_call_slots: dict[int, dict[str, str]] = {}

            stream = await self._create_stream(messages=messages)
            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta.content:
                    reply_parts.append(delta.content)
                    yield delta.content
                for tc_delta in delta.tool_calls or []:
                    slot = tool_call_slots.setdefault(tc_delta.index, {"id": "", "name": "", "arguments": ""})
                    if tc_delta.id:
                        slot["id"] = tc_delta.id
                    if tc_delta.function and tc_delta.function.name:
                        slot["name"] = tc_delta.function.name
                    if tc_delta.function and tc_delta.function.arguments:
                        slot["arguments"] += tc_delta.function.arguments

            job_cards: list[JobCard] = []
            quick_replies: list[str] = []

            if tool_call_slots:
                tool_calls = [
                    _ToolCallLike(id=slot["id"], name=slot["name"], arguments=slot["arguments"])
                    for slot in tool_call_slots.values()
                ]
                tool_messages, job_cards, quick_replies = await self._run_tool_calls(tool_calls, db, user)
                messages.append(
                    {
                        "role": "assistant",
                        "content": "".join(reply_parts) or None,
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {"name": tc.name, "arguments": tc.arguments},
                            }
                            for tc in tool_calls
                        ],
                    }
                )
                messages.extend(tool_messages)

                reply_parts = []
                followup_stream = await self._create_stream(messages=messages)
                async for chunk in followup_stream:
                    if not chunk.choices:
                        continue
                    delta = chunk.choices[0].delta
                    if delta.content:
                        reply_parts.append(delta.content)
                        yield delta.content

            full_reply = "".join(reply_parts) or FALLBACK_EMPTY_REPLY
            db.add(
                self._new_message(
                    session,
                    user,
                    SenderType.AI,
                    MessageType.JOB_CARD if job_cards else MessageType.TEXT,
                    full_reply,
                    metadata=_build_metadata(job_cards, quick_replies),
                )
            )
            await db.flush()

        except Exception:
            # A drop mid-stream isn't safely retryable (we can't tell how much
            # of the reply the user already saw), so we surface the fallback
            # instead of resuming — see _create_stream for the retry that
            # does apply, to establishing the connection.
            logger.exception("chatbot.stream_failed", user_id=str(user.id), session_id=str(session.id))
            db.add(self._new_message(session, user, SenderType.AI, MessageType.ERROR, FALLBACK_ERROR_REPLY))
            await db.flush()
            yield FALLBACK_ERROR_REPLY

    async def _fallback_response(self, db: AsyncSession, session: ChatSession, user: User) -> ChatResponse:
        try:
            db.add(self._new_message(session, user, SenderType.AI, MessageType.ERROR, FALLBACK_ERROR_REPLY))
            await db.flush()
        except Exception:
            logger.exception("chatbot.fallback_persist_failed", user_id=str(user.id), session_id=str(session.id))
        return ChatResponse(reply=FALLBACK_ERROR_REPLY)

    # ------------------------------------------------------------------
    # Tool dispatch
    # ------------------------------------------------------------------

    async def _run_tool_calls(
        self, tool_calls, db: AsyncSession, user: User
    ) -> tuple[list[dict], list[JobCard], list[str]]:
        tool_messages: list[dict] = []
        job_cards: list[JobCard] = []
        quick_replies: list[str] = []

        for call in tool_calls:
            name = call.function.name
            try:
                args = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                logger.warning("chatbot.tool_bad_arguments", tool=name, raw=call.function.arguments)
                args = {}
            else:
                # Only the outcome (job_ids, etc.) was ever visible after
                # the fact — reconstructing what the model actually asked
                # for took a DB trace instead of a log lookup.
                logger.info("chatbot.tool_call", tool=name, user_id=str(user.id), args=args)

            if name == "search_jobs":
                result_text, cards = await self._tool_search_jobs(db, user, args)
                job_cards.extend(cards)
                if cards:
                    quick_replies.extend(QUICK_REPLIES_AFTER_SEARCH)
            elif name == "create_profile":
                result_text = await self._tool_create_profile(db, user, args)
                quick_replies.extend(QUICK_REPLIES_AFTER_PROFILE)
            elif name == "apply_job":
                result_text = await self._tool_apply_job(db, user, args)
            elif name == "get_skill_advice":
                result_text = await self._tool_get_skill_advice(db, args)
            else:
                logger.warning("chatbot.unknown_tool", tool=name)
                result_text = FALLBACK_UNKNOWN_TOOL

            tool_messages.append({"role": "tool", "tool_call_id": call.id, "content": result_text})

        return tool_messages, job_cards, quick_replies

    async def _tool_search_jobs(self, db: AsyncSession, user: User, args: dict) -> tuple[str, list[JobCard]]:
        job_type: JobType | None = None
        raw_job_type = args.get("job_type")
        if raw_job_type:
            try:
                job_type = JobType(raw_job_type)
            except ValueError:
                logger.warning("chatbot.search_jobs_bad_job_type", raw=raw_job_type)

        matches = await find_matches(
            db,
            user,
            skills=args.get("skills"),
            city=args.get("city"),
            salary_min=args.get("salary_min"),
            job_type=job_type,
        )
        if not matches:
            return FALLBACK_NO_MATCHES, []

        cards = [
            JobCard(
                job_id=job.id,
                title_urdu=job.title_urdu,
                salary_label_urdu=job.salary_label_urdu,
                location_city=job.location_city,
                match_score=round(score, 1),
                match_reason=reason,
                employer_rating=job.employer.rating,
                employer_review_count=job.employer.total_reviews,
            )
            for job, score, reason in matches
        ]
        return f"{len(cards)} موزوں نوکریاں ملیں۔", cards

    async def _tool_create_profile(self, db: AsyncSession, user: User, args: dict) -> str:
        name = args.get("name")
        skills = args.get("skills")
        experience_years = args.get("experience_years")
        city = args.get("city")
        salary_min = args.get("expected_salary_min")
        salary_max = args.get("expected_salary_max")

        if name:
            if _is_urdu_script(name):
                user.name_urdu = name
            else:
                user.name_english = name
        if skills:
            user.skills = [{"name": s} for s in skills]
        if experience_years is not None:
            user.experience_years = int(experience_years)
        if city:
            user.location_city = city
        if salary_min is not None:
            user.expected_salary_min = Decimal(str(salary_min))
        if salary_max is not None:
            user.expected_salary_max = Decimal(str(salary_max))

        db.add(user)
        await db.flush()
        return f"پروفائل اپڈیٹ ہو گئی: {user.display_name}"

    async def _tool_apply_job(self, db: AsyncSession, user: User, args: dict) -> str:
        raw_job_id = args.get("job_id", "")
        try:
            job_uuid = uuid.UUID(str(raw_job_id))
        except (ValueError, TypeError):
            return FALLBACK_INVALID_JOB_ID

        job = await db.get(JobListing, job_uuid)
        if job is None or not job.is_active:
            return FALLBACK_JOB_NOT_FOUND

        try:
            # A savepoint, not the whole transaction: a duplicate-application
            # error here must not roll back the user's message (already
            # added to this session earlier in the same turn).
            async with db.begin_nested():
                db.add(Application(job_id=job.id, worker_id=user.id))
        except IntegrityError:
            logger.info("chatbot.duplicate_application", job_id=str(job_uuid), user_id=str(user.id))
            return FALLBACK_ALREADY_APPLIED

        return f"درخواست کامیابی سے جمع ہو گئی: {job.title_urdu}"

    async def _tool_get_skill_advice(self, db: AsyncSession, args: dict) -> str:
        current_skills = {s.strip().lower() for s in (args.get("current_skills") or [])}
        target_job = str(args.get("target_job") or "").strip().lower()

        stmt = (
            select(SkillCourse)
            .where(SkillCourse.is_active.is_(True))
            .order_by(SkillCourse.rating.desc())
            .limit(20)
        )
        candidates = (await db.execute(stmt)).scalars().all()
        if not candidates:
            return FALLBACK_NO_COURSES

        def relevance(course: SkillCourse) -> int:
            tags = course.tag_set
            return len(tags & current_skills) + (1 if target_job and target_job in tags else 0)

        top = sorted(candidates, key=relevance, reverse=True)[:3]
        lines = [f"{c.title_urdu} ({c.provider_name or FALLBACK_UNKNOWN_PROVIDER})" for c in top]
        return "تجویز کردہ کورسز: " + "، ".join(lines)
