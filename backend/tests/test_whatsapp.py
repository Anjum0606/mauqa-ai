"""
Tests for app.routes.whatsapp.

OpenAI, Google STT, and the WhatsApp Cloud API are all mocked — no live
calls. The webhook opens its own DB session per message rather than using
FastAPI's get_db, so tests override get_session_factory with a fake
sessionmaker instead (see routes/whatsapp.py's own docstring on why).
"""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.models.chat import ChatSession
from app.models.enums import MessageType, SenderType, SessionType, UserType
from app.routes import whatsapp as whatsapp_routes
from app.services.employer_chatbot import EmployerChatResponse
from tests.conftest import FakeAsyncSession, make_user
from tests.test_chat import make_message, make_session

WA_ID = "923001234567"
E164_PHONE = "+923001234567"


class _FakeSessionFactory:
    """Stands in for async_sessionmaker — `factory()` returns something
    usable as `async with factory() as db:`, backed by one shared
    FakeAsyncSession so assertions can inspect what the route did."""

    def __init__(self, db: FakeAsyncSession) -> None:
        self.db = db

    def __call__(self) -> "_FakeSessionFactory":
        return self

    async def __aenter__(self) -> FakeAsyncSession:
        return self.db

    async def __aexit__(self, *exc) -> bool:
        return False


class FakeEmployerChatbot:
    def __init__(self, reply: str = "ٹھیک ہے، مزید بتائیں") -> None:
        self.reply = reply
        self.send_calls: list[tuple[str, str | None]] = []

    async def send(self, _db, _user, _session, text: str, *, client_msg_id: str | None = None):
        self.send_calls.append((text, client_msg_id))
        return EmployerChatResponse(reply=self.reply)


def _build_app(db: FakeAsyncSession, chatbot: FakeEmployerChatbot) -> FastAPI:
    app = FastAPI()
    app.include_router(whatsapp_routes.router)
    app.dependency_overrides[whatsapp_routes.get_session_factory] = lambda: _FakeSessionFactory(db)
    app.dependency_overrides[whatsapp_routes.get_employer_chatbot_service] = lambda: chatbot
    return app


async def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _text_payload(wamid: str = "wamid.1", body: str = "لاہور میں ڈرائیور چاہیے") -> dict:
    return {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {"from": WA_ID, "id": wamid, "type": "text", "text": {"body": body}}
                            ]
                        }
                    }
                ]
            }
        ]
    }


def _voice_payload(wamid: str = "wamid.2") -> dict:
    return {
        "entry": [
            {
                "changes": [
                    {
                        "value": {
                            "messages": [
                                {
                                    "from": WA_ID,
                                    "id": wamid,
                                    "type": "audio",
                                    "audio": {"id": "media-1", "mime_type": "audio/ogg; codecs=opus"},
                                }
                            ]
                        }
                    }
                ]
            }
        ]
    }


# ---------------------------------------------------------------------------
# GET /whatsapp/webhook — verification handshake
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_verify_webhook_success(monkeypatch):
    monkeypatch.setattr(whatsapp_routes.settings, "WHATSAPP_VERIFY_TOKEN", "test-token")
    app = FastAPI()
    app.include_router(whatsapp_routes.router)

    async with await _client(app) as client:
        response = await client.get(
            "/whatsapp/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "test-token", "hub.challenge": "12345"},
        )

    assert response.status_code == 200
    assert response.text == "12345"


@pytest.mark.asyncio
async def test_verify_webhook_wrong_token(monkeypatch):
    monkeypatch.setattr(whatsapp_routes.settings, "WHATSAPP_VERIFY_TOKEN", "test-token")
    app = FastAPI()
    app.include_router(whatsapp_routes.router)

    async with await _client(app) as client:
        response = await client.get(
            "/whatsapp/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "12345"},
        )

    assert response.status_code == 403


# ---------------------------------------------------------------------------
# POST /whatsapp/webhook — signature check
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_receive_webhook_rejects_bad_signature(monkeypatch):
    monkeypatch.setattr(whatsapp_routes.whatsapp, "verify_signature", lambda body, sig: False)
    send_mock = AsyncMock()
    monkeypatch.setattr(whatsapp_routes.whatsapp, "send_text_message", send_mock)

    db = FakeAsyncSession(rows_sequence=[])
    chatbot = FakeEmployerChatbot()
    app = _build_app(db, chatbot)

    async with await _client(app) as client:
        response = await client.post("/whatsapp/webhook", json=_text_payload())

    assert response.status_code == 403
    send_mock.assert_not_called()
    assert chatbot.send_calls == []


# ---------------------------------------------------------------------------
# POST /whatsapp/webhook — text message, happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_receive_webhook_text_message_creates_employer_and_replies(monkeypatch):
    monkeypatch.setattr(whatsapp_routes.whatsapp, "verify_signature", lambda body, sig: True)
    send_mock = AsyncMock()
    monkeypatch.setattr(whatsapp_routes.whatsapp, "send_text_message", send_mock)

    # execute() call order in _handle_message for a brand-new user/session:
    # 1) dup check (empty)  2) user lookup (empty)  3) active-session lookup (empty)
    db = FakeAsyncSession(rows_sequence=[[], [], []])
    chatbot = FakeEmployerChatbot(reply="ٹھیک ہے، مزید تفصیل بتائیں")
    app = _build_app(db, chatbot)

    async with await _client(app) as client:
        response = await client.post(
            "/whatsapp/webhook",
            json=_text_payload(wamid="wamid.new", body="لاہور میں ڈرائیور چاہیے"),
            headers={"X-Hub-Signature-256": "sha256=irrelevant-because-mocked"},
        )

    assert response.status_code == 200
    send_mock.assert_awaited_once_with(WA_ID, "ٹھیک ہے، مزید تفصیل بتائیں")
    assert chatbot.send_calls == [("لاہور میں ڈرائیور چاہیے", "wamid.new")]

    created_user = next(u for u in db.added if hasattr(u, "phone_number"))
    assert created_user.phone_number == E164_PHONE
    assert created_user.user_type == UserType.EMPLOYER

    created_session = next(s for s in db.added if isinstance(s, ChatSession))
    assert created_session.session_type == SessionType.WHATSAPP_JOB_POST


# ---------------------------------------------------------------------------
# POST /whatsapp/webhook — dedup by wamid (WhatsApp retry)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_receive_webhook_dedupes_by_wamid(monkeypatch):
    monkeypatch.setattr(whatsapp_routes.whatsapp, "verify_signature", lambda body, sig: True)
    send_mock = AsyncMock()
    monkeypatch.setattr(whatsapp_routes.whatsapp, "send_text_message", send_mock)

    user = make_user(user_type=UserType.EMPLOYER, phone_number=E164_PHONE)
    session = make_session(user, session_type=SessionType.WHATSAPP_JOB_POST)
    original = make_message(
        session,
        sender_type=SenderType.USER,
        client_msg_id="wamid.dup",
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    ai_reply = make_message(
        session,
        sender_type=SenderType.AI,
        message_type=MessageType.TEXT,
        content_text="پہلے سے جواب دیا جا چکا ہے",
        created_at=datetime(2026, 1, 1, 0, 0, 5, tzinfo=timezone.utc),
    )

    # _already_replied does exactly two execute() calls: the dup lookup,
    # then the AI-reply lookup — the route returns before any further query.
    db = FakeAsyncSession(rows_sequence=[[original], [ai_reply]])
    chatbot = FakeEmployerChatbot()
    app = _build_app(db, chatbot)

    async with await _client(app) as client:
        response = await client.post("/whatsapp/webhook", json=_text_payload(wamid="wamid.dup"))

    assert response.status_code == 200
    send_mock.assert_awaited_once_with(WA_ID, "پہلے سے جواب دیا جا چکا ہے")
    assert chatbot.send_calls == []  # no re-run of OpenAI on a WhatsApp retry


# ---------------------------------------------------------------------------
# POST /whatsapp/webhook — voice note
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_receive_webhook_voice_message_transcribes_then_replies(monkeypatch):
    monkeypatch.setattr(whatsapp_routes.whatsapp, "verify_signature", lambda body, sig: True)
    send_mock = AsyncMock()
    monkeypatch.setattr(whatsapp_routes.whatsapp, "send_text_message", send_mock)
    monkeypatch.setattr(
        whatsapp_routes.whatsapp, "get_media_url", AsyncMock(return_value="https://cdn.example/media-1")
    )
    monkeypatch.setattr(whatsapp_routes.whatsapp, "download_media", AsyncMock(return_value=b"fake-ogg-bytes"))
    monkeypatch.setattr(whatsapp_routes.stt, "transcribe", AsyncMock(return_value="لاہور میں مالی چاہیے"))

    db = FakeAsyncSession(rows_sequence=[[], [], []])
    chatbot = FakeEmployerChatbot(reply="سمجھ گیا")
    app = _build_app(db, chatbot)

    async with await _client(app) as client:
        response = await client.post("/whatsapp/webhook", json=_voice_payload(wamid="wamid.voice"))

    assert response.status_code == 200
    assert chatbot.send_calls == [("لاہور میں مالی چاہیے", "wamid.voice")]
    send_mock.assert_awaited_once_with(WA_ID, "سمجھ گیا")


@pytest.mark.asyncio
async def test_receive_webhook_voice_transcription_failure_sends_fallback(monkeypatch):
    monkeypatch.setattr(whatsapp_routes.whatsapp, "verify_signature", lambda body, sig: True)
    send_mock = AsyncMock()
    monkeypatch.setattr(whatsapp_routes.whatsapp, "send_text_message", send_mock)
    monkeypatch.setattr(
        whatsapp_routes.whatsapp, "get_media_url", AsyncMock(return_value="https://cdn.example/media-1")
    )
    monkeypatch.setattr(whatsapp_routes.whatsapp, "download_media", AsyncMock(return_value=b"fake-ogg-bytes"))
    monkeypatch.setattr(whatsapp_routes.stt, "transcribe", AsyncMock(return_value=None))

    db = FakeAsyncSession(rows_sequence=[[], [], []])
    chatbot = FakeEmployerChatbot()
    app = _build_app(db, chatbot)

    async with await _client(app) as client:
        response = await client.post("/whatsapp/webhook", json=_voice_payload(wamid="wamid.voice2"))

    assert response.status_code == 200
    send_mock.assert_awaited_once_with(WA_ID, whatsapp_routes.FALLBACK_VOICE_UNCLEAR)
    assert chatbot.send_calls == []
