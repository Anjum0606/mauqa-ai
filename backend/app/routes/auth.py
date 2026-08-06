"""
Auth routes: send-otp, verify-otp, logout, me, delete-account.

See app/core/security.py's module docstring for the full phone-OTP flow —
Firebase's client SDK owns sending the actual SMS; this router only
rate-limits the request, verifies the resulting ID token, and issues our
own app-level session JWT.
"""

from __future__ import annotations

from datetime import datetime, timezone

import redis.asyncio as aioredis
import structlog
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import (
    TokenPayload,
    blacklist_token,
    create_access_token,
    enforce_otp_rate_limit,
    get_current_token,
    get_current_user,
    get_redis,
    verify_firebase_id_token,
)
from app.models.enums import UserType
from app.models.user import User
from app.schemas.base import PHONE_NUMBER_PATTERN
from app.schemas.user import UserRead

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


class SendOtpRequest(BaseModel):
    phone_number: str = Field(pattern=PHONE_NUMBER_PATTERN)


class SendOtpResponse(BaseModel):
    status: str = "ok"


class VerifyOtpRequest(BaseModel):
    # The Firebase ID token returned to the client after it completes
    # Firebase's own phone-auth SMS challenge.
    id_token: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserRead


class StatusResponse(BaseModel):
    status: str = "ok"


@router.post("/send-otp", response_model=SendOtpResponse)
async def send_otp(
    body: SendOtpRequest, redis: aioredis.Redis = Depends(get_redis)
) -> SendOtpResponse:
    """Server-side gate before the client triggers Firebase's SMS challenge.
    We never send the SMS ourselves — only rate-limit how often a phone
    number may attempt it."""
    await enforce_otp_rate_limit(redis, body.phone_number)
    return SendOtpResponse()


@router.post("/verify-otp", response_model=TokenResponse)
async def verify_otp(
    body: VerifyOtpRequest, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    identity = await verify_firebase_id_token(body.id_token)

    stmt = select(User).where(
        (User.firebase_uid == identity.firebase_uid) | (User.phone_number == identity.phone_number)
    )
    user = (await db.execute(stmt)).scalars().first()

    if user is None:
        user = User(
            phone_number=identity.phone_number,
            firebase_uid=identity.firebase_uid,
            user_type=UserType.WORKER,
        )
        try:
            # A savepoint, not the whole transaction: losing the race with a
            # concurrent verify-otp for the same phone must not roll back
            # anything else this request has already done.
            async with db.begin_nested():
                db.add(user)
        except IntegrityError:
            logger.info("auth.verify_otp_race", phone_number=identity.phone_number)
            user = (await db.execute(stmt)).scalars().first()
            if user is None:
                raise
    else:
        user.firebase_uid = identity.firebase_uid
        user.last_active_at = datetime.now(timezone.utc)

    await db.flush()
    access_token = create_access_token(user.id)
    return TokenResponse(access_token=access_token, user=UserRead.model_validate(user))


@router.post("/logout", response_model=StatusResponse)
async def logout(
    token: TokenPayload = Depends(get_current_token),
    redis: aioredis.Redis = Depends(get_redis),
) -> StatusResponse:
    await blacklist_token(redis, token)
    return StatusResponse()


@router.get("/me", response_model=UserRead)
async def me(user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(user)


@router.delete("/delete-account", response_model=StatusResponse)
async def delete_account(
    user: User = Depends(get_current_user),
    token: TokenPayload = Depends(get_current_token),
    db: AsyncSession = Depends(get_db),
    redis: aioredis.Redis = Depends(get_redis),
) -> StatusResponse:
    await db.delete(user)
    await blacklist_token(redis, token)
    logger.info("auth.account_deleted", user_id=str(user.id))
    return StatusResponse()
