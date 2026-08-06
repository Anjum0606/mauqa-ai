"""Tests for app.routes.applications. DB access goes through FakeAsyncSession;
get_current_user is overridden directly so these don't need a real token."""

from __future__ import annotations

import uuid

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.enums import ApplicationStatus, UserType
from app.models.user import User
from app.routes import applications as applications_routes
from tests.conftest import FakeAsyncSession, make_application, make_job, make_user


def _build_app(db: FakeAsyncSession, current_user: User) -> FastAPI:
    app = FastAPI()
    app.include_router(applications_routes.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: current_user
    return app


async def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_apply_to_job_success():
    employer = make_user(user_type=UserType.EMPLOYER)
    worker = make_user()
    job = make_job(employer)
    db = FakeAsyncSession(rows=[], by_id={job.id: job})
    app = _build_app(db, worker)

    async with await _client(app) as client:
        response = await client.post("/applications", json={"job_id": str(job.id)})

    assert response.status_code == 200
    body = response.json()
    assert body["job_id"] == str(job.id)
    assert body["worker_id"] == str(worker.id)
    assert body["ai_match_score"] is not None
    assert body["ai_match_reason"]


@pytest.mark.asyncio
async def test_apply_to_job_idempotent_on_duplicate():
    employer = make_user(user_type=UserType.EMPLOYER)
    worker = make_user()
    job = make_job(employer)
    existing = make_application(job, worker)
    db = FakeAsyncSession(rows=[existing], by_id={job.id: job})
    db.raise_on_nested = IntegrityError("insert", {}, Exception("duplicate"))
    app = _build_app(db, worker)

    async with await _client(app) as client:
        response = await client.post("/applications", json={"job_id": str(job.id)})

    assert response.status_code == 200
    assert response.json()["id"] == str(existing.id)


@pytest.mark.asyncio
async def test_apply_to_job_not_found():
    db = FakeAsyncSession(by_id={})
    app = _build_app(db, make_user())

    async with await _client(app) as client:
        response = await client.post("/applications", json={"job_id": str(uuid.uuid4())})

    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "job_not_found"


@pytest.mark.asyncio
async def test_apply_to_inactive_job_rejected():
    employer = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer, is_active=False)
    db = FakeAsyncSession(by_id={job.id: job})
    app = _build_app(db, make_user())

    async with await _client(app) as client:
        response = await client.post("/applications", json={"job_id": str(job.id)})

    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "job_not_active"


@pytest.mark.asyncio
async def test_apply_to_own_job_rejected():
    employer = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer)
    db = FakeAsyncSession(by_id={job.id: job})
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.post("/applications", json={"job_id": str(job.id)})

    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "cannot_apply_own_job"


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_my_applications():
    employer = make_user(user_type=UserType.EMPLOYER)
    worker = make_user()
    job = make_job(employer)
    application = make_application(job, worker, worker_id=worker.id)
    db = FakeAsyncSession(rows=[application])
    app = _build_app(db, worker)

    async with await _client(app) as client:
        response = await client.get("/applications")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["job"]["id"] == str(job.id)


# ---------------------------------------------------------------------------
# status update
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_update_application_status_owner_success():
    employer = make_user(user_type=UserType.EMPLOYER)
    worker = make_user()
    job = make_job(employer)
    application = make_application(job, worker)
    db = FakeAsyncSession(by_id={application.id: application})
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.patch(
            f"/applications/{application.id}/status",
            json={"status": "shortlisted", "employer_notes": "acha profile hai"},
        )

    assert response.status_code == 200
    assert response.json()["status"] == "shortlisted"
    assert application.status == ApplicationStatus.SHORTLISTED
    assert application.employer_notes == "acha profile hai"


@pytest.mark.asyncio
async def test_update_application_status_forbidden_for_non_owner():
    employer = make_user(user_type=UserType.EMPLOYER)
    worker = make_user()
    other = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer)
    application = make_application(job, worker)
    db = FakeAsyncSession(by_id={application.id: application})
    app = _build_app(db, other)

    async with await _client(app) as client:
        response = await client.patch(
            f"/applications/{application.id}/status", json={"status": "shortlisted"}
        )

    assert response.status_code == 403
    assert application.status == ApplicationStatus.PENDING


# ---------------------------------------------------------------------------
# ai-score
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_ai_score_as_worker():
    employer = make_user(user_type=UserType.EMPLOYER)
    worker = make_user()
    job = make_job(employer)
    application = make_application(job, worker)
    db = FakeAsyncSession(by_id={application.id: application})
    app = _build_app(db, worker)

    async with await _client(app) as client:
        response = await client.get(f"/applications/{application.id}/ai-score")

    assert response.status_code == 200
    body = response.json()
    assert body["application_id"] == str(application.id)
    assert 0 <= body["score"] <= 100


@pytest.mark.asyncio
async def test_get_ai_score_as_employer():
    employer = make_user(user_type=UserType.EMPLOYER)
    worker = make_user()
    job = make_job(employer)
    application = make_application(job, worker)
    db = FakeAsyncSession(by_id={application.id: application})
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.get(f"/applications/{application.id}/ai-score")

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_get_ai_score_forbidden_for_third_party():
    employer = make_user(user_type=UserType.EMPLOYER)
    worker = make_user()
    stranger = make_user()
    job = make_job(employer)
    application = make_application(job, worker)
    db = FakeAsyncSession(by_id={application.id: application})
    app = _build_app(db, stranger)

    async with await _client(app) as client:
        response = await client.get(f"/applications/{application.id}/ai-score")

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_ai_score_application_not_found():
    db = FakeAsyncSession(by_id={})
    app = _build_app(db, make_user())

    async with await _client(app) as client:
        response = await client.get(f"/applications/{uuid.uuid4()}/ai-score")

    assert response.status_code == 404
