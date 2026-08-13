"""Subscription routes: read-only quota/usage for the current employer.

No write endpoint here on purpose — plan_type upgrades are a manual DB
update for now (see app/services/subscriptions.py's module docstring).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.enums import UserType
from app.models.user import User
from app.schemas.subscription import SubscriptionRead
from app.services.jobs import ERROR_NOT_AN_EMPLOYER
from app.services.subscriptions import get_or_create_subscription

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("/me", response_model=SubscriptionRead)
async def get_my_subscription(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> SubscriptionRead:
    if current_user.user_type not in (UserType.EMPLOYER, UserType.BOTH):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_NOT_AN_EMPLOYER)

    subscription = await get_or_create_subscription(db, current_user)
    return SubscriptionRead.model_validate(subscription)
