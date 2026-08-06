"""Tests for app.routes.jobs. DB access goes through FakeAsyncSession;
get_current_user is overridden directly so these don't need a real token."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.enums import JobType, UserType
from app.models.user import User
from app.routes import jobs as jobs_routes
from tests.conftest import FakeAsyncSession, make_application, make_job, make_user


def _build_app(db: FakeAsyncSession, current_user: User) -> FastAPI:
    app = FastAPI()
    app.include_router(jobs_routes.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: current_user
    return app


async def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


_VALID_JOB_BODY = {
    "title_urdu": "ڈرائیور درکار ہے",
    "description_urdu": "تجربہ کار ڈرائیور درکار ہے",
    "job_type": "full_time",
    "category": "driver",
    "salary_min": "30000",
    "salary_max": "40000",
    "location_city": "Lahore",
}


# ---------------------------------------------------------------------------
# create
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_job_requires_employer_role():
    worker = make_user(user_type=UserType.WORKER)
    app = _build_app(FakeAsyncSession(), worker)

    async with await _client(app) as client:
        response = await client.post("/jobs", json=_VALID_JOB_BODY)

    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "not_an_employer"


@pytest.mark.asyncio
async def test_create_job_success():
    employer = make_user(user_type=UserType.EMPLOYER)
    db = FakeAsyncSession()
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.post("/jobs", json=_VALID_JOB_BODY)

    assert response.status_code == 201
    body = response.json()
    assert body["employer_id"] == str(employer.id)
    assert body["title_urdu"] == _VALID_JOB_BODY["title_urdu"]
    assert body["salary_label_urdu"]


# ---------------------------------------------------------------------------
# list
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_jobs_returns_active_jobs():
    employer = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer)
    db = FakeAsyncSession(rows=[job])
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.get("/jobs")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["id"] == str(job.id)


@pytest.mark.asyncio
async def test_list_jobs_city_filter_normalizes_embellishment_to_exact_match():
    """Regression test: 'Lahore, Pakistan' must still match a plain
    'Lahore' listing, via normalization down to the bare city name — not
    via a bidirectional substring match, which would let a short fragment
    like "Kot" collide with unrelated cities (Sialkot, Kotri). See
    app/core/search.py's city_ilike/normalize_city."""
    from sqlalchemy.dialects import postgresql

    employer = make_user(user_type=UserType.EMPLOYER)
    db = FakeAsyncSession(rows=[])
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.get("/jobs", params={"city": "Lahore, Pakistan"})

    assert response.status_code == 200
    compiled = str(
        db.captured_stmts[0].compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "'Lahore'" in compiled
    assert "%" not in compiled  # exact match on the normalized name, not a substring match


@pytest.mark.asyncio
async def test_list_jobs_category_filter_is_still_a_loose_substring_match():
    """Unlike city, category is free text with no name-collision risk, so
    it keeps the bidirectional substring match — see app/core/search.py's
    loose_ilike docstring for why the two fields are treated differently."""
    from sqlalchemy.dialects import postgresql

    employer = make_user(user_type=UserType.EMPLOYER)
    db = FakeAsyncSession(rows=[])
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.get("/jobs", params={"category": "driver jobs"})

    assert response.status_code == 200
    compiled = str(
        db.captured_stmts[0].compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "concat" in compiled.lower()
    assert "driver jobs" in compiled
    assert "driver jobs" in compiled
    assert "%driver jobs%" in compiled


# ---------------------------------------------------------------------------
# get / patch / delete
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_job_increments_views_count():
    employer = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer)
    assert job.views_count == 0
    db = FakeAsyncSession(by_id={job.id: job})
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.get(f"/jobs/{job.id}")

    assert response.status_code == 200
    assert response.json()["views_count"] == 1
    assert job.views_count == 1


@pytest.mark.asyncio
async def test_get_job_not_found():
    db = FakeAsyncSession(by_id={})
    app = _build_app(db, make_user())

    async with await _client(app) as client:
        response = await client.get(f"/jobs/{uuid.uuid4()}")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_job_owner_success():
    employer = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer)
    db = FakeAsyncSession(by_id={job.id: job})
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.patch(f"/jobs/{job.id}", json={"salary_min": "35000"})

    assert response.status_code == 200
    assert Decimal(str(response.json()["salary_min"])) == Decimal("35000")
    assert job.salary_min == Decimal("35000")


@pytest.mark.asyncio
async def test_update_job_forbidden_for_non_owner():
    employer = make_user(user_type=UserType.EMPLOYER)
    other_employer = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer)
    db = FakeAsyncSession(by_id={job.id: job})
    app = _build_app(db, other_employer)

    async with await _client(app) as client:
        response = await client.patch(f"/jobs/{job.id}", json={"salary_min": "35000"})

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_delete_job_soft_deletes():
    employer = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer, is_active=True)
    db = FakeAsyncSession(by_id={job.id: job})
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.delete(f"/jobs/{job.id}")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert job.is_active is False


@pytest.mark.asyncio
async def test_delete_job_forbidden_for_non_owner():
    employer = make_user(user_type=UserType.EMPLOYER)
    other_employer = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer, is_active=True)
    db = FakeAsyncSession(by_id={job.id: job})
    app = _build_app(db, other_employer)

    async with await _client(app) as client:
        response = await client.delete(f"/jobs/{job.id}")

    assert response.status_code == 403
    assert job.is_active is True


# ---------------------------------------------------------------------------
# applicants
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_applicants_owner_success():
    employer = make_user(user_type=UserType.EMPLOYER)
    worker = make_user()
    job = make_job(employer)
    application = make_application(job, worker)
    db = FakeAsyncSession(rows=[application], by_id={job.id: job})
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.get(f"/jobs/{job.id}/applicants")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["worker"]["id"] == str(worker.id)


@pytest.mark.asyncio
async def test_list_applicants_forbidden_for_non_owner():
    employer = make_user(user_type=UserType.EMPLOYER)
    other_employer = make_user(user_type=UserType.EMPLOYER)
    job = make_job(employer)
    db = FakeAsyncSession(by_id={job.id: job})
    app = _build_app(db, other_employer)

    async with await _client(app) as client:
        response = await client.get(f"/jobs/{job.id}/applicants")

    assert response.status_code == 403


# ---------------------------------------------------------------------------
# nearby / recommended
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_nearby_jobs_returns_distance_in_km_sorted():
    employer = make_user(user_type=UserType.EMPLOYER)
    close_job = make_job(employer, location_lat=31.5, location_lng=74.3)
    far_job = make_job(employer, location_lat=31.6, location_lng=74.4)
    db = FakeAsyncSession(rows=[(close_job, 2000.0), (far_job, 8000.0)])
    app = _build_app(db, employer)

    async with await _client(app) as client:
        response = await client.get("/jobs/nearby", params={"lat": 31.5, "lng": 74.3, "radius_km": 15})

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 2
    assert body[0]["job"]["id"] == str(close_job.id)
    assert body[0]["distance_km"] == 2.0
    assert body[1]["distance_km"] == 8.0


@pytest.mark.asyncio
async def test_recommended_jobs_uses_find_matches(monkeypatch):
    worker = make_user()
    job = make_job(make_user(user_type=UserType.EMPLOYER))

    async def fake_find_matches(*_args, **_kwargs):
        return [(job, 88.5, "تمام مطلوبہ ہنر موجود")]

    monkeypatch.setattr(jobs_routes, "find_matches", fake_find_matches)
    app = _build_app(FakeAsyncSession(), worker)

    async with await _client(app) as client:
        response = await client.get("/jobs/recommended")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["job"]["id"] == str(job.id)
    assert body[0]["match_score"] == 88.5
