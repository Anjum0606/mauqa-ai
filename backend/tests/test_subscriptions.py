"""
Tests for app.services.subscriptions and GET /subscriptions/me.

No live DB — same FakeAsyncSession double as the rest of this suite (see
tests/conftest.py).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.enums import PlanType, UserType
from app.models.subscription import EmployerSubscription
from app.models.user import User
from app.routes import subscriptions as subscriptions_routes
from app.services.subscriptions import (
    PLAN_POST_LIMITS,
    enforce_post_quota,
    get_or_create_subscription,
    increment_posts_used,
)
from tests.conftest import FakeAsyncSession, apply_orm_defaults, make_user


def make_subscription(employer: User, **overrides) -> EmployerSubscription:
    defaults = dict(
        id=uuid.uuid4(),
        user_id=employer.id,
        plan_type=PlanType.FREE,
        post_limit=PLAN_POST_LIMITS[PlanType.FREE],
        posts_used=0,
        billing_period_start=datetime.now(timezone.utc),
    )
    defaults.update(overrides)
    return apply_orm_defaults(EmployerSubscription(**defaults))


# ---------------------------------------------------------------------------
# get_or_create_subscription
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_or_create_creates_free_tier_for_new_employer():
    employer = make_user(user_type=UserType.EMPLOYER)
    db = FakeAsyncSession(rows=[])

    subscription = await get_or_create_subscription(db, employer)

    assert subscription.plan_type == PlanType.FREE
    assert subscription.post_limit == 5
    assert subscription.posts_used == 0
    assert subscription in db.added


@pytest.mark.asyncio
async def test_get_or_create_leaves_fresh_period_untouched():
    employer = make_user(user_type=UserType.EMPLOYER)
    now = datetime.now(timezone.utc)
    existing = make_subscription(employer, posts_used=3, billing_period_start=now)
    db = FakeAsyncSession(rows=[existing])

    subscription = await get_or_create_subscription(db, employer)

    assert subscription is existing
    assert subscription.posts_used == 3


@pytest.mark.asyncio
async def test_get_or_create_resets_when_billing_period_is_a_past_calendar_month():
    employer = make_user(user_type=UserType.EMPLOYER)
    now = datetime.now(timezone.utc)
    stale_start = (now.replace(day=1) - timedelta(days=1)).replace(day=1)  # first of last month
    existing = make_subscription(employer, posts_used=5, billing_period_start=stale_start)
    db = FakeAsyncSession(rows=[existing])

    subscription = await get_or_create_subscription(db, employer)

    assert subscription.posts_used == 0
    assert subscription.billing_period_start > stale_start


# ---------------------------------------------------------------------------
# enforce_post_quota
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_enforce_post_quota_allows_under_limit():
    employer = make_user(user_type=UserType.EMPLOYER)
    existing = make_subscription(employer, plan_type=PlanType.FREE, post_limit=5, posts_used=4)
    db = FakeAsyncSession(rows=[existing])

    subscription = await enforce_post_quota(db, employer)

    assert subscription.posts_used == 4


@pytest.mark.asyncio
async def test_enforce_post_quota_raises_at_limit():
    employer = make_user(user_type=UserType.EMPLOYER)
    existing = make_subscription(employer, plan_type=PlanType.FREE, post_limit=5, posts_used=5)
    db = FakeAsyncSession(rows=[existing])

    with pytest.raises(HTTPException) as exc_info:
        await enforce_post_quota(db, employer)

    assert exc_info.value.status_code == 403
    assert exc_info.value.detail["error"] == "post_quota_exceeded"


@pytest.mark.asyncio
async def test_enforce_post_quota_business_tier_is_unlimited():
    employer = make_user(user_type=UserType.EMPLOYER)
    existing = make_subscription(employer, plan_type=PlanType.BUSINESS, post_limit=None, posts_used=9999)
    db = FakeAsyncSession(rows=[existing])

    subscription = await enforce_post_quota(db, employer)

    assert subscription.posts_used == 9999


# ---------------------------------------------------------------------------
# increment_posts_used
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_increment_posts_used():
    employer = make_user(user_type=UserType.EMPLOYER)
    subscription = make_subscription(employer, posts_used=2)
    db = FakeAsyncSession()

    await increment_posts_used(db, subscription)

    assert subscription.posts_used == 3
    assert db.flush_count == 1


# ---------------------------------------------------------------------------
# GET /subscriptions/me
# ---------------------------------------------------------------------------


def _build_app(db: FakeAsyncSession, current_user: User) -> FastAPI:
    app = FastAPI()
    app.include_router(subscriptions_routes.router)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: current_user
    return app


async def _client(app: FastAPI) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.asyncio
async def test_get_my_subscription_requires_employer_role():
    worker = make_user(user_type=UserType.WORKER)
    app = _build_app(FakeAsyncSession(), worker)

    async with await _client(app) as client:
        response = await client.get("/subscriptions/me")

    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "not_an_employer"


@pytest.mark.asyncio
async def test_get_my_subscription_returns_usage():
    employer = make_user(user_type=UserType.EMPLOYER)
    existing = make_subscription(employer, plan_type=PlanType.PROFESSIONAL, post_limit=20, posts_used=6)
    app = _build_app(FakeAsyncSession(rows=[existing]), employer)

    async with await _client(app) as client:
        response = await client.get("/subscriptions/me")

    assert response.status_code == 200
    body = response.json()
    assert body["plan_type"] == "professional"
    assert body["post_limit"] == 20
    assert body["posts_used"] == 6
    assert body["posts_remaining"] == 14
