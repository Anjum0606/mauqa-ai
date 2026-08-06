"""
Tests for app.routes.chat.

ChatbotService is replaced with FakeChatbotService below rather than mocking
OpenAI internals here — chatbot.py's own OpenAI-facing behavior already has
full coverage in test_chatbot.py; these tests are about the route layer
(ownership checks, idempotent session/message creation, WS wiring).
"""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from fastapi import FastAPI, WebSocketDisconnect
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError
from starlette.testclient import TestClient

from app.core.database import get_db
from app.core.security import create_access_token, get_current_user, get_redis
from app.models.chat import ChatMessage, ChatSession
from app.models.enums import MessageType, SenderType, SessionType
from app.models.user import User
from app.routes import chat as chat_routes
from app.services.chatbot import ChatResponse, JobCard
from tests.conftest import FakeAsyncSession, FakeRedis, apply_orm_defaults, make_user


class FakeChatbotService:
    def __init__(self, send_result: ChatResponse | None = None, stream_chunks: list[str] | None = None) -> None:
        self.send_result = send_result
        self.stream_chunks = stream_chunks or []
        self.send_calls: list[tuple[str, str | None]] = []

    async def send(self, _db, _user, _session, content_text: str, *, client_msg_id: str | None = None):
        self.send_calls.append((content_text, client_msg_id))
        return self.send_result

    async def stream(self, _db, _user, _session, _content_text: str):
        for chunk in self.stream_chunks:
            yield chunk


def make_session(user: User, **overrides) -> ChatSession:
    defaults = dict(id=uuid.uuid4(), user_id=user.id, session_type=SessionType.JOB_SEARCH, is_active=True)
    defaults.update(overrides)
    return apply_orm_defaults(ChatSession(**defaults))


def make_message(session: ChatSession, **overrides) -> ChatMessage:
    defaults = dict(
        id=uuid.uuid4(),
        session_id=session.id,
        user_id=session.user_id,
        sender_type=SenderType.USER,
        message_type=MessageType.TEXT,
        content_text="hello",
    )
    defaults.update(overrides)
    return apply_orm_defaults(ChatMessage(**defaults))


def _build_app(db: FakeAsyncSession, current_user: User, chatbot=None) -> FastAPI:
    app = FastAPI()
    app.include_router(chat_routes.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: current_user
    if chatbot is not None:
        app.dependency_overrides[chat_routes.get_chatbot_service] = lambda: chatbot
    return app


async def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


# ---------------------------------------------------------------------------
# sessions
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_session_creates_new_when_none_active():
    user = make_user()
    db = FakeAsyncSession(rows=[])
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.post("/chat/sessions", json={"session_type": "job_search"})

    assert response.status_code == 200
    assert response.json()["user_id"] == str(user.id)
    assert response.json()["session_type"] == "job_search"


@pytest.mark.asyncio
async def test_create_session_returns_existing_active_session():
    user = make_user()
    existing = make_session(user)
    db = FakeAsyncSession(rows=[existing])
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.post("/chat/sessions", json={"session_type": "support"})

    assert response.status_code == 200
    assert response.json()["id"] == str(existing.id)


@pytest.mark.asyncio
async def test_create_session_race_falls_back_to_winner():
    user = make_user()
    winner = make_session(user)
    db = FakeAsyncSession(rows_sequence=[[], [winner]])
    db.raise_on_nested = IntegrityError("insert", {}, Exception("dup"))
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.post("/chat/sessions", json={"session_type": "job_search"})

    assert response.status_code == 200
    assert response.json()["id"] == str(winner.id)


@pytest.mark.asyncio
async def test_list_sessions_returns_users_sessions():
    user = make_user()
    session = make_session(user)
    db = FakeAsyncSession(rows=[session])
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.get("/chat/sessions")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["id"] == str(session.id)


# ---------------------------------------------------------------------------
# messages (read)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_messages_owner_success():
    user = make_user()
    session = make_session(user)
    message = make_message(session, content_text="assalam o alaikum")
    db = FakeAsyncSession(by_id={session.id: session}, rows=[message])
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.get(f"/chat/sessions/{session.id}/messages")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["content_text"] == "assalam o alaikum"


@pytest.mark.asyncio
async def test_get_messages_forbidden_for_non_owner():
    owner = make_user()
    stranger = make_user()
    session = make_session(owner)
    db = FakeAsyncSession(by_id={session.id: session})
    app = _build_app(db, stranger)

    async with await _client(app) as client:
        response = await client.get(f"/chat/sessions/{session.id}/messages")

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_messages_session_not_found():
    db = FakeAsyncSession(by_id={})
    app = _build_app(db, make_user())

    async with await _client(app) as client:
        response = await client.get(f"/chat/sessions/{uuid.uuid4()}/messages")

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# messages (send)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_send_message_success():
    user = make_user()
    session = make_session(user)
    db = FakeAsyncSession(by_id={session.id: session})
    result = ChatResponse(
        reply="aap ke liye job mili hai",
        job_cards=[
            JobCard(
                job_id=uuid.uuid4(),
                title_urdu="ڈرائیور",
                salary_label_urdu="روپے 30,000 ماہانہ",
                location_city="Lahore",
                match_score=88.5,
                match_reason="تمام مطلوبہ ہنر موجود",
                employer_rating=Decimal("4.50"),
                employer_review_count=12,
            )
        ],
        quick_replies=["ہاں", "نہیں"],
        tokens_used=42,
    )
    fake_chatbot = FakeChatbotService(send_result=result)
    app = _build_app(db, user, chatbot=fake_chatbot)

    async with await _client(app) as client:
        response = await client.post(
            f"/chat/sessions/{session.id}/messages", json={"content_text": "mujhe job chahiye"}
        )

    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "aap ke liye job mili hai"
    assert len(body["job_cards"]) == 1
    assert body["job_cards"][0]["match_score"] == 88.5
    assert Decimal(str(body["job_cards"][0]["employer_rating"])) == Decimal("4.50")
    assert body["job_cards"][0]["employer_review_count"] == 12
    assert body["quick_replies"] == ["ہاں", "نہیں"]
    assert body["tokens_used"] == 42
    assert fake_chatbot.send_calls == [("mujhe job chahiye", None)]


@pytest.mark.asyncio
async def test_send_message_rejected_when_session_ended():
    user = make_user()
    session = make_session(user, is_active=False)
    db = FakeAsyncSession(by_id={session.id: session})
    app = _build_app(db, user, chatbot=FakeChatbotService())

    async with await _client(app) as client:
        response = await client.post(f"/chat/sessions/{session.id}/messages", json={"content_text": "hi"})

    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "session_ended"


@pytest.mark.asyncio
async def test_send_message_forbidden_for_non_owner():
    owner = make_user()
    stranger = make_user()
    session = make_session(owner)
    db = FakeAsyncSession(by_id={session.id: session})
    app = _build_app(db, stranger, chatbot=FakeChatbotService())

    async with await _client(app) as client:
        response = await client.post(f"/chat/sessions/{session.id}/messages", json={"content_text": "hi"})

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_send_message_duplicate_client_msg_id_replays_saved_reply_without_calling_chatbot():
    user = make_user()
    session = make_session(user)
    duplicate_user_msg = make_message(session, client_msg_id="offline-123")
    ai_reply = make_message(
        session,
        sender_type=SenderType.AI,
        content_text="pehle hi jawab de chuka hoon",
        message_metadata={"quick_replies": ["ٹھیک ہے"]},
    )
    db = FakeAsyncSession(by_id={session.id: session}, rows_sequence=[[duplicate_user_msg], [ai_reply]])
    fake_chatbot = FakeChatbotService()
    app = _build_app(db, user, chatbot=fake_chatbot)

    async with await _client(app) as client:
        response = await client.post(
            f"/chat/sessions/{session.id}/messages",
            json={"content_text": "mujhe job chahiye", "client_msg_id": "offline-123"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "pehle hi jawab de chuka hoon"
    assert body["job_cards"] == []
    assert body["quick_replies"] == ["ٹھیک ہے"]
    assert fake_chatbot.send_calls == []  # never re-processed


# ---------------------------------------------------------------------------
# WebSocket streaming — uses Starlette's sync TestClient, which is what
# supports websocket_connect(); httpx's ASGITransport (used above) doesn't.
# ---------------------------------------------------------------------------


def test_ws_stream_authenticates_and_streams_chunks():
    user = make_user()
    session = make_session(user)
    db = FakeAsyncSession(by_id={user.id: user, session.id: session})
    fake_chatbot = FakeChatbotService(stream_chunks=["as", "sal", "am"])
    app = _build_app(db, user, chatbot=fake_chatbot)
    app.dependency_overrides[get_redis] = lambda: FakeRedis()
    token = create_access_token(user.id)

    with TestClient(app) as client, client.websocket_connect(
        f"/chat/sessions/{session.id}/stream?token={token}"
    ) as ws:
        ws.send_json({"content_text": "assalam o alaikum"})
        chunks = [ws.receive_json() for _ in range(3)]
        done = ws.receive_json()

    assert [c["text"] for c in chunks] == ["as", "sal", "am"]
    assert done == {"type": "done"}
    assert db.commit_count == 1


def test_ws_stream_rejects_invalid_token():
    user = make_user()
    session = make_session(user)
    db = FakeAsyncSession(by_id={user.id: user, session.id: session})
    app = _build_app(db, user, chatbot=FakeChatbotService())
    app.dependency_overrides[get_redis] = lambda: FakeRedis()

    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"/chat/sessions/{session.id}/stream?token=garbage"):
                pass
