"""
Tests for app.routes.auth.

Firebase verification is mocked at app.routes.auth.verify_firebase_id_token
(no real credentials, no network call). The DB and Redis are the fakes in
tests/conftest.py — a fresh FastAPI app carrying only the auth router is
built per test so these don't depend on item 9's full router registration.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    ERROR_INVALID_FIREBASE_TOKEN,
    FirebaseIdentity,
    create_access_token,
    get_redis,
)
from app.models.enums import UserType
from app.models.user import User
from app.routes import auth as auth_routes
from tests.conftest import FakeAsyncSession, FakeRedis, make_user


def _build_app(db: FakeAsyncSession, redis: FakeRedis) -> FastAPI:
    app = FastAPI()
    app.include_router(auth_routes.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_redis] = lambda: redis
    return app


async def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _stub_firebase_identity(identity: object):
    """verify_firebase_id_token is a coroutine function — a plain lambda
    monkeypatched in its place would make `await verify_firebase_id_token(...)`
    raise TypeError, since the lambda's return value isn't awaitable."""

    async def _verify(_token: str):
        return identity

    return _verify


# ---------------------------------------------------------------------------
# send-otp
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_send_otp_ok_and_increments_rate_limit_counter():
    redis = FakeRedis()
    app = _build_app(FakeAsyncSession(), redis)

    async with await _client(app) as client:
        response = await client.post("/auth/send-otp", json={"phone_number": "+923001234567"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert redis.counters["otp:ratelimit:+923001234567"] == 1


@pytest.mark.asyncio
async def test_send_otp_rejects_malformed_phone_number():
    app = _build_app(FakeAsyncSession(), FakeRedis())

    async with await _client(app) as client:
        response = await client.post("/auth/send-otp", json={"phone_number": "03001234567"})

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_send_otp_rate_limited_after_threshold():
    redis = FakeRedis()
    app = _build_app(FakeAsyncSession(), redis)
    phone = "+923001234567"

    async with await _client(app) as client:
        for _ in range(settings.OTP_RATE_LIMIT_PER_HOUR):
            ok = await client.post("/auth/send-otp", json={"phone_number": phone})
            assert ok.status_code == 200

        blocked = await client.post("/auth/send-otp", json={"phone_number": phone})

    assert blocked.status_code == 429
    assert blocked.json()["detail"]["error"] == "otp_rate_limited"


# ---------------------------------------------------------------------------
# verify-otp
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_verify_otp_creates_new_user(monkeypatch):
    monkeypatch.setattr(
        auth_routes,
        "verify_firebase_id_token",
        _stub_firebase_identity(FirebaseIdentity(firebase_uid="fb-1", phone_number="+923001234567")),
    )
    db = FakeAsyncSession(rows=[])
    app = _build_app(db, FakeRedis())

    async with await _client(app) as client:
        response = await client.post("/auth/verify-otp", json={"id_token": "whatever"})

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["user"]["phone_number"] == "+923001234567"
    new_users = [u for u in db.added if isinstance(u, User)]
    assert len(new_users) == 1
    assert new_users[0].user_type == UserType.WORKER
    assert new_users[0].firebase_uid == "fb-1"


@pytest.mark.asyncio
async def test_verify_otp_existing_user_updates_firebase_uid(monkeypatch):
    existing = make_user(firebase_uid=None)
    monkeypatch.setattr(
        auth_routes,
        "verify_firebase_id_token",
        _stub_firebase_identity(FirebaseIdentity(firebase_uid="fb-new", phone_number=existing.phone_number)),
    )
    db = FakeAsyncSession(rows=[existing])
    app = _build_app(db, FakeRedis())

    async with await _client(app) as client:
        response = await client.post("/auth/verify-otp", json={"id_token": "whatever"})

    assert response.status_code == 200
    assert existing.firebase_uid == "fb-new"
    assert not any(isinstance(u, User) for u in db.added)  # no duplicate row created


@pytest.mark.asyncio
async def test_verify_otp_concurrent_insert_race_falls_back_to_existing_row(monkeypatch):
    """Two verify-otp calls for the same brand-new phone race each other; the
    loser's insert raises IntegrityError inside the savepoint and must fall
    back to the row the winner just committed, not bubble up a 500."""
    from sqlalchemy.exc import IntegrityError

    winner_row = make_user(firebase_uid="fb-winner")
    monkeypatch.setattr(
        auth_routes,
        "verify_firebase_id_token",
        _stub_firebase_identity(FirebaseIdentity(firebase_uid="fb-loser", phone_number=winner_row.phone_number)),
    )
    db = FakeAsyncSession(rows_sequence=[[], [winner_row]])
    db.raise_on_nested = IntegrityError("insert", {}, Exception("dup"))
    app = _build_app(db, FakeRedis())

    async with await _client(app) as client:
        response = await client.post("/auth/verify-otp", json={"id_token": "whatever"})

    assert response.status_code == 200
    assert response.json()["user"]["phone_number"] == winner_row.phone_number


@pytest.mark.asyncio
async def test_verify_otp_invalid_firebase_token_returns_401(monkeypatch):
    from fastapi import HTTPException

    async def _raise(_token):
        raise HTTPException(status_code=401, detail=ERROR_INVALID_FIREBASE_TOKEN)

    monkeypatch.setattr(auth_routes, "verify_firebase_id_token", _raise)
    app = _build_app(FakeAsyncSession(), FakeRedis())

    async with await _client(app) as client:
        response = await client.post("/auth/verify-otp", json={"id_token": "bad"})

    assert response.status_code == 401
    assert response.json()["detail"]["error"] == "invalid_firebase_token"


# ---------------------------------------------------------------------------
# me / logout / delete-account (require a valid app session token)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_me_returns_current_user():
    user = make_user()
    db = FakeAsyncSession(by_id={user.id: user})
    app = _build_app(db, FakeRedis())
    token = create_access_token(user.id)

    async with await _client(app) as client:
        response = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["phone_number"] == user.phone_number


@pytest.mark.asyncio
async def test_me_without_token_returns_401():
    app = _build_app(FakeAsyncSession(), FakeRedis())

    async with await _client(app) as client:
        response = await client.get("/auth/me")

    assert response.status_code == 401
    assert response.json()["detail"]["error"] == "missing_token"


@pytest.mark.asyncio
async def test_logout_blacklists_token_so_it_stops_working():
    user = make_user()
    db = FakeAsyncSession(by_id={user.id: user})
    redis = FakeRedis()
    app = _build_app(db, redis)
    token = create_access_token(user.id)
    headers = {"Authorization": f"Bearer {token}"}

    async with await _client(app) as client:
        logout_response = await client.post("/auth/logout", headers=headers)
        me_after_logout = await client.get("/auth/me", headers=headers)

    assert logout_response.status_code == 200
    assert me_after_logout.status_code == 401
    assert me_after_logout.json()["detail"]["error"] == "invalid_token"


@pytest.mark.asyncio
async def test_delete_account_deletes_user_and_blacklists_token():
    user = make_user()
    db = FakeAsyncSession(by_id={user.id: user})
    redis = FakeRedis()
    app = _build_app(db, redis)
    token = create_access_token(user.id)
    headers = {"Authorization": f"Bearer {token}"}

    async with await _client(app) as client:
        response = await client.delete("/auth/delete-account", headers=headers)

    assert response.status_code == 200
    assert user in db.deleted
    assert user.id not in db.by_id
