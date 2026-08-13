"""Pydantic schemas for the subscriptions resource — mirrors app/models/subscription.py."""

from __future__ import annotations

from datetime import datetime

from app.models.enums import PlanType
from app.schemas.base import ORMModel


class SubscriptionRead(ORMModel):
    plan_type: PlanType
    post_limit: int | None
    posts_used: int
    posts_remaining: int | None
    billing_period_start: datetime
