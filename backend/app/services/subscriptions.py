"""
Employer job-posting quota.

There is no payment integration yet (JazzCash/EasyPaisa are last on the
roadmap on purpose), so plan_type upgrades are a manual DB update for
now — no self-serve checkout, no admin API. If you manually upgrade an
employer, set BOTH columns together:

    UPDATE employer_subscriptions
       SET plan_type = 'professional', post_limit = 20
     WHERE user_id = '<uuid>';

(free=5, professional=20, business=NULL for unlimited — see PLAN_POST_LIMITS
below). get_or_create_subscription() only sets post_limit at row-creation
time; it does not re-derive it from plan_type on every read.

posts_used resets monthly via a lazy check-on-read here, not a scheduled
job — Celery isn't wired up anywhere in this codebase yet (app/worker.py
doesn't exist despite being referenced in docker-compose.yml), so standing
up real Beat infrastructure for one housekeeping check would be
disproportionate. A lazy check inside get_or_create_subscription() is
correct-by-construction: it can't be missed by a worker that's down,
because there's no worker in the loop at all.
"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import PlanType
from app.models.subscription import EmployerSubscription
from app.models.user import User

PLAN_POST_LIMITS: dict[PlanType, int | None] = {
    PlanType.FREE: 5,
    PlanType.PROFESSIONAL: 20,
    PlanType.BUSINESS: None,  # unlimited
}

ERROR_POST_QUOTA_EXCEEDED = {
    "error": "post_quota_exceeded",
    "message_urdu": "اس مہینے نوکری پوسٹ کرنے کی حد ختم ہو گئی ہے۔",
    "message_english": "You've reached this month's job-posting limit.",
}


def _month_index(dt: datetime) -> int:
    return dt.year * 12 + dt.month


def _billing_period_is_stale(billing_period_start: datetime, now: datetime) -> bool:
    """True once the calendar month has advanced past billing_period_start's month."""
    return _month_index(now) > _month_index(billing_period_start)


async def get_or_create_subscription(db: AsyncSession, user: User) -> EmployerSubscription:
    stmt = select(EmployerSubscription).where(EmployerSubscription.user_id == user.id)
    subscription = (await db.execute(stmt)).scalar_one_or_none()

    if subscription is None:
        subscription = EmployerSubscription(
            user_id=user.id,
            plan_type=PlanType.FREE,
            post_limit=PLAN_POST_LIMITS[PlanType.FREE],
        )
        db.add(subscription)
        await db.flush()
        return subscription

    now = datetime.now(timezone.utc)
    if _billing_period_is_stale(subscription.billing_period_start, now):
        subscription.posts_used = 0
        subscription.billing_period_start = now
        await db.flush()

    return subscription


async def enforce_post_quota(db: AsyncSession, user: User) -> EmployerSubscription:
    """Raises 403 if the employer's monthly post quota is used up.

    Returns the subscription so the caller can pass it straight to
    increment_posts_used() after a successful post, without a second query.
    """
    subscription = await get_or_create_subscription(db, user)
    if subscription.post_limit is not None and subscription.posts_used >= subscription.post_limit:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_POST_QUOTA_EXCEEDED
        )
    return subscription


async def increment_posts_used(db: AsyncSession, subscription: EmployerSubscription) -> None:
    subscription.posts_used += 1
    await db.flush()
