"""
Tests for app.services.chatbot.ChatbotService.

The OpenAI client is fully mocked — no live API calls. DB access is backed
by a small FakeAsyncSession double rather than a real session (same
"duck-typed stand-in" approach as tests/test_matching.py's FakeUser/FakeJob):
these tests are about ChatbotService's own control flow — tool dispatch,
retries, and failure handling — not about exercising real SQL.
"""

import asyncio
import json
import uuid
from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from openai import RateLimitError

from app.models.chat import ChatMessage, ChatSession
from app.models.enums import MessageType, SenderType, SessionType
from app.models.user import User
from app.services import chatbot

# ---------------------------------------------------------------------------
# Fakes: OpenAI response shapes (just enough of the SDK's shape for
# chatbot.py's own code to work against — .choices[0].message.content,
# .tool_calls, .model_dump(), .usage.total_tokens)
# ---------------------------------------------------------------------------


@dataclass
class FakeFunctionCall:
    name: str
    arguments: str


@dataclass
class FakeToolCall:
    id: str
    function: FakeFunctionCall


@dataclass
class FakeMessage:
    content: str | None = None
    tool_calls: list[FakeToolCall] | None = None

    def model_dump(self, exclude_none: bool = False) -> dict:
        data = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            data["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in self.tool_calls
            ]
        if exclude_none:
            data = {k: v for k, v in data.items() if v is not None}
        return data


@dataclass
class FakeUsage:
    total_tokens: int


@dataclass
class FakeChoice:
    message: FakeMessage


@dataclass
class FakeCompletion:
    choices: list[FakeChoice]
    usage: FakeUsage | None = None


def _text_completion(content: str, tokens: int = 10) -> FakeCompletion:
    return FakeCompletion(
        choices=[FakeChoice(message=FakeMessage(content=content))],
        usage=FakeUsage(total_tokens=tokens),
    )


def _tool_call_completion(name: str, arguments: dict, call_id: str = "call_1", tokens: int = 10) -> FakeCompletion:
    tool_call = FakeToolCall(id=call_id, function=FakeFunctionCall(name=name, arguments=json.dumps(arguments)))
    return FakeCompletion(
        choices=[FakeChoice(message=FakeMessage(content=None, tool_calls=[tool_call]))],
        usage=FakeUsage(total_tokens=tokens),
    )


def _rate_limit_error() -> RateLimitError:
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    response = httpx.Response(status_code=429, request=request)
    return RateLimitError("rate limited", response=response, body=None)


# ---------------------------------------------------------------------------
# Fakes: DB session — only the calls ChatbotService actually makes
# (execute/add/flush/get) are implemented.
# ---------------------------------------------------------------------------


class FakeResult:
    def __init__(self, items: list) -> None:
        self._items = items

    def scalars(self) -> "FakeResult":
        return self

    def all(self) -> list:
        return self._items


class FakeAsyncSession:
    def __init__(self, history: list | None = None, get_result=None) -> None:
        self.added: list = []
        self.flush_count = 0
        self._history = history or []
        self._get_result = get_result

    async def execute(self, _stmt):
        return FakeResult(self._history)

    def add(self, obj) -> None:
        self.added.append(obj)

    async def flush(self) -> None:
        self.flush_count += 1

    async def get(self, _model, _pk):
        return self._get_result


# ---------------------------------------------------------------------------
# Fixtures / builders
# ---------------------------------------------------------------------------


def _make_service() -> chatbot.ChatbotService:
    service = chatbot.ChatbotService()
    service._client = MagicMock()
    service._client.chat.completions.create = AsyncMock()
    return service


def _make_user() -> User:
    return User(id=uuid.uuid4(), phone_number="+923001234567", skills=[], location_city="Lahore")


def _make_session(user: User) -> ChatSession:
    return ChatSession(id=uuid.uuid4(), user_id=user.id, session_type=SessionType.JOB_SEARCH, is_active=True)


@pytest.fixture(autouse=True)
def _no_real_sleep(monkeypatch):
    """Retry tests would otherwise wait several real seconds for tenacity's
    exponential backoff. Tenacity's async sleep ultimately calls
    asyncio.sleep() (confirmed against the installed tenacity version), so
    stubbing that out keeps every test near-instant."""

    async def _instant_sleep(_seconds):
        return None

    monkeypatch.setattr(asyncio, "sleep", _instant_sleep)


# ---------------------------------------------------------------------------
# Tool call routing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_jobs_tool_call_returns_job_cards(monkeypatch):
    service = _make_service()
    user = _make_user()
    session = _make_session(user)
    db = FakeAsyncSession()

    fake_job = SimpleNamespace(
        id=uuid.uuid4(),
        title_urdu="ڈرائیور",
        salary_label_urdu="روپے 30,000 - 40,000 ماہانہ",
        location_city="Lahore",
        employer=SimpleNamespace(rating=Decimal("4.50"), total_reviews=12),
    )

    async def fake_find_matches(*_args, **_kwargs):
        return [(fake_job, 88.5, "تمام مطلوبہ ہنر موجود")]

    monkeypatch.setattr(chatbot, "find_matches", fake_find_matches)

    service._client.chat.completions.create.side_effect = [
        _tool_call_completion("search_jobs", {"city": "Lahore"}),
        _text_completion("aap ke liye ek job mili hai."),
    ]

    response = await service.send(db, user, session, "mujhe Lahore mein job chahiye")

    assert response.reply == "aap ke liye ek job mili hai."
    assert len(response.job_cards) == 1
    assert response.job_cards[0].job_id == fake_job.id
    assert response.job_cards[0].match_score == 88.5
    assert response.job_cards[0].employer_rating == Decimal("4.50")
    assert response.job_cards[0].employer_review_count == 12
    assert response.quick_replies == chatbot.QUICK_REPLIES_AFTER_SEARCH
    assert service._client.chat.completions.create.call_count == 2

    ai_messages = [m for m in db.added if isinstance(m, ChatMessage) and m.sender_type == SenderType.AI]
    assert len(ai_messages) == 1
    assert ai_messages[0].message_type == MessageType.JOB_CARD


@pytest.mark.asyncio
async def test_create_profile_tool_call_updates_user_and_picks_name_field():
    service = _make_service()
    user = _make_user()
    session = _make_session(user)
    db = FakeAsyncSession()

    service._client.chat.completions.create.side_effect = [
        _tool_call_completion(
            "create_profile",
            {"name": "Ahmed", "skills": ["driving"], "experience_years": 5, "city": "Karachi"},
        ),
        _text_completion("profile save ho gayi."),
    ]

    response = await service.send(db, user, session, "mera naam Ahmed hai, main driver hoon")

    assert response.reply == "profile save ho gayi."
    # Latin-script name -> name_english, not name_urdu.
    assert user.name_english == "Ahmed"
    assert user.name_urdu is None
    assert user.skills == [{"name": "driving"}]
    assert user.experience_years == 5
    assert user.location_city == "Karachi"
    assert response.quick_replies == chatbot.QUICK_REPLIES_AFTER_PROFILE


# ---------------------------------------------------------------------------
# No-results path — must be explained honestly, never papered over
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_search_jobs_no_matches_tells_the_model_plainly(monkeypatch):
    service = _make_service()
    user = _make_user()
    session = _make_session(user)
    db = FakeAsyncSession()

    async def fake_find_matches(*_args, **_kwargs):
        return []

    monkeypatch.setattr(chatbot, "find_matches", fake_find_matches)

    service._client.chat.completions.create.side_effect = [
        _tool_call_completion("search_jobs", {"city": "Multan"}),
        _text_completion("filhaal koi job nahi mili."),
    ]

    response = await service.send(db, user, session, "Multan mein job dikhao")

    assert response.job_cards == []
    assert response.quick_replies == []  # only added when there are cards to react to

    # The tool result fed back to the model must say plainly that nothing
    # came back — the model has nothing to invent a job from.
    second_call_messages = service._client.chat.completions.create.call_args_list[1].kwargs["messages"]
    tool_messages = [m for m in second_call_messages if m.get("role") == "tool"]
    assert any(m["content"] == chatbot.FALLBACK_NO_MATCHES for m in tool_messages)


# ---------------------------------------------------------------------------
# Retry behaviour on rate limits
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rate_limit_retries_then_succeeds():
    service = _make_service()
    user = _make_user()
    session = _make_session(user)
    db = FakeAsyncSession()

    service._client.chat.completions.create.side_effect = [
        _rate_limit_error(),
        _rate_limit_error(),
        _text_completion("teesri koshish mein kaamyab"),
    ]

    response = await service.send(db, user, session, "assalam o alaikum")

    assert response.reply == "teesri koshish mein kaamyab"
    assert service._client.chat.completions.create.call_count == 3


@pytest.mark.asyncio
async def test_rate_limit_exhausts_retries_and_falls_back():
    service = _make_service()
    user = _make_user()
    session = _make_session(user)
    db = FakeAsyncSession()

    # stop_after_attempt(3) -> exactly 3 attempts, every one fails.
    service._client.chat.completions.create.side_effect = [
        _rate_limit_error(),
        _rate_limit_error(),
        _rate_limit_error(),
    ]

    response = await service.send(db, user, session, "assalam o alaikum")

    assert service._client.chat.completions.create.call_count == 3
    assert response.reply == chatbot.FALLBACK_ERROR_REPLY
    assert response.tokens_used == 0
    assert response.job_cards == []
    assert response.quick_replies == []


# ---------------------------------------------------------------------------
# Failure returns the Urdu fallback, never raises
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unexpected_error_returns_fallback_not_a_stack_trace():
    service = _make_service()
    user = _make_user()
    session = _make_session(user)
    db = FakeAsyncSession()

    # Not one of the retryable OpenAI errors -> tenacity doesn't retry it at
    # all, but send() must still catch it and never let it propagate.
    service._client.chat.completions.create.side_effect = RuntimeError("boom, something broke")

    response = await service.send(db, user, session, "hello")

    assert service._client.chat.completions.create.call_count == 1
    assert response.reply == chatbot.FALLBACK_ERROR_REPLY
    assert response.tokens_used == 0
    assert response.job_cards == []
    assert response.quick_replies == []

    error_messages = [
        m for m in db.added if isinstance(m, ChatMessage) and m.message_type == MessageType.ERROR
    ]
    assert len(error_messages) == 1
    assert error_messages[0].content_text == chatbot.FALLBACK_ERROR_REPLY
