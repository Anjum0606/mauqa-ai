"""
Auth building blocks: Firebase phone-OTP verification, our own app-level
session token, and Redis-backed OTP rate limiting.

Flow:
  1. Client calls POST /auth/send-otp with a phone number. We rate-limit
     here (Redis, sliding window per hour) before the client is allowed to
     trigger Firebase's own client-SDK SMS challenge — this is the only
     place OTP-bombing can be stopped server-side, since the SMS itself is
     sent by Firebase's client SDK, not by us.
  2. The client completes Firebase's phone-auth challenge and receives a
     Firebase ID token. It calls POST /auth/verify-otp with that token.
  3. We verify the ID token with the Firebase Admin SDK (verify_firebase_id_token),
     upsert the User row, and issue our own signed JWT (create_access_token)
     for the client to send as `Authorization: Bearer <token>` on every
     later request — that JWT, not the Firebase token, is what
     get_current_user checks.
  4. Logout blacklists the JWT's jti in Redis until it would have expired
     anyway, so a stolen-but-logged-out token stops working immediately.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import firebase_admin
import redis.asyncio as aioredis
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.database import get_db
from app.models.user import User

# ============================================================================
# Error bodies — shape matches main.py's exception handlers (error/message_urdu/message_english)
# ============================================================================

ERROR_MISSING_TOKEN = {
    "error": "missing_token",
    "message_urdu": "لاگ ان ضروری ہے۔",
    "message_english": "Login required.",
}
ERROR_INVALID_TOKEN = {
    "error": "invalid_token",
    "message_urdu": "سیشن ختم ہو گیا، دوبارہ لاگ ان کریں۔",
    "message_english": "Session expired, please log in again.",
}
ERROR_ACCOUNT_BANNED = {
    "error": "account_banned",
    "message_urdu": "یہ اکاؤنٹ معطل ہے۔",
    "message_english": "This account has been suspended.",
}
ERROR_INVALID_FIREBASE_TOKEN = {
    "error": "invalid_firebase_token",
    "message_urdu": "تصدیقی کوڈ درست نہیں یا میعاد ختم ہو گئی۔",
    "message_english": "Verification failed or the code has expired.",
}
ERROR_OTP_RATE_LIMITED = {
    "error": "otp_rate_limited",
    "message_urdu": "بہت زیادہ کوششیں۔ کچھ دیر بعد دوبارہ کوشش کریں۔",
    "message_english": "Too many attempts. Please try again later.",
}

# ============================================================================
# Firebase — verifying the ID token the client gets after phone-auth
# ============================================================================

ACCESS_TOKEN_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 30
OTP_RATE_LIMIT_WINDOW_SECONDS = 3600

_firebase_app: firebase_admin.App | None = None


def _get_firebase_app() -> firebase_admin.App:
    """Lazily initializes the Firebase Admin app on first use, so importing
    this module (or running tests that monkeypatch verify_firebase_id_token)
    never touches disk or needs real credentials configured."""
    global _firebase_app
    if _firebase_app is None:
        cred = credentials.Certificate(settings.FIREBASE_CREDENTIALS_PATH)
        _firebase_app = firebase_admin.initialize_app(cred, name="mauqa")
    return _firebase_app


@dataclass(slots=True)
class FirebaseIdentity:
    firebase_uid: str
    phone_number: str


async def verify_firebase_id_token(id_token: str) -> FirebaseIdentity:
    """Verify a Firebase phone-auth ID token. Raises HTTPException(401) on
    any invalid, expired, or malformed token — never lets a firebase_admin
    exception reach the caller directly."""
    try:
        decoded = await run_in_threadpool(
            firebase_auth.verify_id_token, id_token, app=_get_firebase_app()
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=ERROR_INVALID_FIREBASE_TOKEN
        ) from exc

    phone_number = decoded.get("phone_number")
    firebase_uid = decoded.get("uid")
    if not phone_number or not firebase_uid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=ERROR_INVALID_FIREBASE_TOKEN
        )
    return FirebaseIdentity(firebase_uid=firebase_uid, phone_number=phone_number)


# ============================================================================
# Redis client + OTP rate limiting
# ============================================================================

_redis_client: aioredis.Redis | None = None


def _get_redis_client() -> aioredis.Redis:
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis_client


async def get_redis() -> aioredis.Redis:
    """FastAPI dependency yielding the shared Redis client."""
    return _get_redis_client()


async def enforce_otp_rate_limit(redis: aioredis.Redis, phone_number: str) -> None:
    """Fixed-window limiter: at most settings.OTP_RATE_LIMIT_PER_HOUR OTP
    requests per phone number per rolling hour. Raises HTTPException(429)
    once the limit is exceeded."""
    key = f"otp:ratelimit:{phone_number}"
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, OTP_RATE_LIMIT_WINDOW_SECONDS)
    if count > settings.OTP_RATE_LIMIT_PER_HOUR:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=ERROR_OTP_RATE_LIMITED
        )


# ============================================================================
# App-level session token (issued by us after Firebase verification)
# ============================================================================


@dataclass(slots=True)
class TokenPayload:
    user_id: uuid.UUID
    jti: str
    expires_at: datetime


def create_access_token(user_id: uuid.UUID) -> str:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    claims = {
        "sub": str(user_id),
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": expires_at,
    }
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=ACCESS_TOKEN_ALGORITHM)


def decode_access_token(token: str) -> TokenPayload:
    try:
        claims = jwt.decode(token, settings.SECRET_KEY, algorithms=[ACCESS_TOKEN_ALGORITHM])
        return TokenPayload(
            user_id=uuid.UUID(claims["sub"]),
            jti=claims["jti"],
            expires_at=datetime.fromtimestamp(claims["exp"], tz=timezone.utc),
        )
    except (JWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=ERROR_INVALID_TOKEN
        ) from exc


def _blacklist_key(jti: str) -> str:
    return f"jwt:blacklist:{jti}"


async def blacklist_token(redis: aioredis.Redis, payload: TokenPayload) -> None:
    """Called on logout. TTL matches the token's remaining lifetime — no
    point keeping the blacklist entry around after the token would have
    expired naturally anyway."""
    ttl_seconds = max(int((payload.expires_at - datetime.now(timezone.utc)).total_seconds()), 1)
    await redis.setex(_blacklist_key(payload.jti), ttl_seconds, "1")


async def _is_blacklisted(redis: aioredis.Redis, jti: str) -> bool:
    return bool(await redis.exists(_blacklist_key(jti)))


# ============================================================================
# FastAPI dependencies
# ============================================================================

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    redis: aioredis.Redis = Depends(get_redis),
) -> TokenPayload:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=ERROR_MISSING_TOKEN)
    payload = decode_access_token(credentials.credentials)
    if await _is_blacklisted(redis, payload.jti):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=ERROR_INVALID_TOKEN)
    return payload


async def get_current_user(
    token: TokenPayload = Depends(get_current_token),
    db: AsyncSession = Depends(get_db),
) -> User:
    user = await db.get(User, token.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=ERROR_INVALID_TOKEN)
    if user.is_banned:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_ACCOUNT_BANNED)
    return user
