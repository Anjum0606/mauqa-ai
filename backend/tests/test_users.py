"""Tests for app.routes.users. DB access goes through FakeAsyncSession;
get_current_user is overridden directly so these don't need a real token."""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.routes import users as users_routes
from tests.conftest import FakeAsyncSession, make_user


def _build_app(db: FakeAsyncSession, current_user: User) -> FastAPI:
    app = FastAPI()
    app.include_router(users_routes.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: current_user
    return app


async def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


# ---------------------------------------------------------------------------
# create
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_user_success():
    db = FakeAsyncSession(rows=[])
    app = _build_app(db, make_user())  # create doesn't require auth

    async with await _client(app) as client:
        response = await client.post(
            "/users",
            json={"phone_number": "+923001234567", "firebase_uid": "fb-1"},
        )

    assert response.status_code == 201
    assert response.json()["phone_number"] == "+923001234567"


@pytest.mark.asyncio
async def test_create_user_conflict_when_phone_already_registered():
    existing = make_user(phone_number="+923001234567")
    db = FakeAsyncSession(rows=[existing])
    app = _build_app(db, make_user())

    async with await _client(app) as client:
        response = await client.post(
            "/users",
            json={"phone_number": "+923001234567", "firebase_uid": "fb-new"},
        )

    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "already_registered"


# ---------------------------------------------------------------------------
# get
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_user_returns_profile():
    target = make_user()
    db = FakeAsyncSession(by_id={target.id: target})
    app = _build_app(db, make_user())  # viewer need not be the target

    async with await _client(app) as client:
        response = await client.get(f"/users/{target.id}")

    assert response.status_code == 200
    assert response.json()["id"] == str(target.id)


@pytest.mark.asyncio
async def test_get_user_not_found():
    db = FakeAsyncSession(by_id={})
    app = _build_app(db, make_user())

    async with await _client(app) as client:
        response = await client.get(f"/users/{uuid.uuid4()}")

    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "user_not_found"


# ---------------------------------------------------------------------------
# patch
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_user_self_success():
    user = make_user()
    db = FakeAsyncSession(by_id={user.id: user})
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.patch(
            f"/users/{user.id}", json={"location_city": "Karachi", "experience_years": 4}
        )

    assert response.status_code == 200
    assert response.json()["location_city"] == "Karachi"
    assert response.json()["experience_years"] == 4
    assert user.location_city == "Karachi"


@pytest.mark.asyncio
async def test_update_user_forbidden_for_someone_else():
    user = make_user()
    other = make_user()
    db = FakeAsyncSession(by_id={user.id: user})
    app = _build_app(db, other)

    async with await _client(app) as client:
        response = await client.patch(f"/users/{user.id}", json={"location_city": "Karachi"})

    assert response.status_code == 403
    assert user.location_city != "Karachi"


# ---------------------------------------------------------------------------
# skills
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_skill_appends_new_skill():
    user = make_user(skills=[])
    db = FakeAsyncSession(by_id={user.id: user})
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.post(
            f"/users/{user.id}/skills", json={"skill": {"name": "driving", "years": 3}}
        )

    assert response.status_code == 200
    assert user.skills == [{"name": "driving", "years": 3}]


@pytest.mark.asyncio
async def test_add_skill_is_idempotent_for_duplicate_name_case_insensitive():
    user = make_user(skills=[{"name": "Driving"}])
    db = FakeAsyncSession(by_id={user.id: user})
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.post(
            f"/users/{user.id}/skills", json={"skill": {"name": "driving"}}
        )

    assert response.status_code == 200
    assert user.skills == [{"name": "Driving"}]  # unchanged, no duplicate added


@pytest.mark.asyncio
async def test_remove_skill_removes_matching_entry_case_insensitive():
    user = make_user(skills=[{"name": "Driving"}, {"name": "cooking"}])
    db = FakeAsyncSession(by_id={user.id: user})
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.request(
            "DELETE", f"/users/{user.id}/skills", json={"name": "DRIVING"}
        )

    assert response.status_code == 200
    assert user.skills == [{"name": "cooking"}]


@pytest.mark.asyncio
async def test_remove_skill_missing_is_a_noop_not_an_error():
    user = make_user(skills=[{"name": "cooking"}])
    db = FakeAsyncSession(by_id={user.id: user})
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.request(
            "DELETE", f"/users/{user.id}/skills", json={"name": "electrician"}
        )

    assert response.status_code == 200
    assert user.skills == [{"name": "cooking"}]


# ---------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_user_stats_self_only():
    user = make_user()
    db = FakeAsyncSession(
        by_id={user.id: user},
        rows_sequence=[[3], [1], [1], [2], [1]],
    )
    app = _build_app(db, user)

    async with await _client(app) as client:
        response = await client.get(f"/users/{user.id}/stats")

    assert response.status_code == 200
    body = response.json()
    assert body["applications_total"] == 3
    assert body["applications_pending"] == 1
    assert body["applications_hired"] == 1
    assert body["jobs_posted"] == 2
    assert body["jobs_active"] == 1


@pytest.mark.asyncio
async def test_get_user_stats_forbidden_for_someone_else():
    user = make_user()
    other = make_user()
    db = FakeAsyncSession(by_id={user.id: user})
    app = _build_app(db, other)

    async with await _client(app) as client:
        response = await client.get(f"/users/{user.id}/stats")

    assert response.status_code == 403
