"""User routes: create, get, patch, skills add/remove, stats."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.application import Application
from app.models.enums import ApplicationStatus
from app.models.job import JobListing
from app.models.user import User
from app.schemas.user import SkillAdd, SkillRemove, UserCreate, UserRead, UserStats, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])

ERROR_USER_NOT_FOUND = {
    "error": "user_not_found",
    "message_urdu": "صارف نہیں ملا۔",
    "message_english": "User not found.",
}
ERROR_NOT_YOUR_PROFILE = {
    "error": "forbidden",
    "message_urdu": "آپ کو اجازت نہیں ہے۔",
    "message_english": "You don't have permission to do this.",
}
ERROR_ALREADY_REGISTERED = {
    "error": "already_registered",
    "message_urdu": "یہ فون نمبر پہلے سے رجسٹرڈ ہے۔",
    "message_english": "This phone number is already registered.",
}


def _ensure_self(user_id: uuid.UUID, current_user: User) -> None:
    if current_user.id != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_NOT_YOUR_PROFILE)


async def _get_user_or_404(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=ERROR_USER_NOT_FOUND)
    return user


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, db: AsyncSession = Depends(get_db)) -> UserRead:
    stmt = select(User).where(
        (User.phone_number == body.phone_number) | (User.firebase_uid == body.firebase_uid)
    )
    existing = (await db.execute(stmt)).scalars().first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ERROR_ALREADY_REGISTERED)

    user = User(**body.model_dump())
    db.add(user)
    await db.flush()
    return UserRead.model_validate(user)


@router.get("/{user_id}", response_model=UserRead)
async def get_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> UserRead:
    user = await _get_user_or_404(db, user_id)
    return UserRead.model_validate(user)


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserRead:
    _ensure_self(user_id, current_user)
    user = await _get_user_or_404(db, user_id)

    for field_name, value in body.model_dump(exclude_unset=True).items():
        setattr(user, field_name, value)

    await db.flush()
    return UserRead.model_validate(user)


@router.post("/{user_id}/skills", response_model=UserRead)
async def add_skill(
    user_id: uuid.UUID,
    body: SkillAdd,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserRead:
    _ensure_self(user_id, current_user)
    user = await _get_user_or_404(db, user_id)

    existing_names = {str(s.get("name", "")).strip().lower() for s in user.skills}
    new_name = body.skill.name.strip().lower()
    if new_name not in existing_names:
        # Reassign (don't .append()) — JSONB mutation in place isn't tracked
        # by SQLAlchemy's change detection, only attribute reassignment is.
        user.skills = [*user.skills, body.skill.model_dump(exclude_none=True)]

    await db.flush()
    return UserRead.model_validate(user)


@router.delete("/{user_id}/skills", response_model=UserRead)
async def remove_skill(
    user_id: uuid.UUID,
    body: SkillRemove,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserRead:
    _ensure_self(user_id, current_user)
    user = await _get_user_or_404(db, user_id)

    target = body.name.strip().lower()
    user.skills = [s for s in user.skills if str(s.get("name", "")).strip().lower() != target]

    await db.flush()
    return UserRead.model_validate(user)


@router.get("/{user_id}/stats", response_model=UserStats)
async def get_user_stats(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserStats:
    _ensure_self(user_id, current_user)
    user = await _get_user_or_404(db, user_id)

    applications_total = (
        await db.execute(
            select(func.count()).select_from(Application).where(Application.worker_id == user_id)
        )
    ).scalar_one()
    applications_pending = (
        await db.execute(
            select(func.count())
            .select_from(Application)
            .where(Application.worker_id == user_id, Application.status == ApplicationStatus.PENDING)
        )
    ).scalar_one()
    applications_hired = (
        await db.execute(
            select(func.count())
            .select_from(Application)
            .where(Application.worker_id == user_id, Application.status == ApplicationStatus.HIRED)
        )
    ).scalar_one()
    jobs_posted = (
        await db.execute(
            select(func.count()).select_from(JobListing).where(JobListing.employer_id == user_id)
        )
    ).scalar_one()
    jobs_active = (
        await db.execute(
            select(func.count())
            .select_from(JobListing)
            .where(JobListing.employer_id == user_id, JobListing.is_active.is_(True))
        )
    ).scalar_one()

    return UserStats(
        applications_total=applications_total,
        applications_pending=applications_pending,
        applications_hired=applications_hired,
        jobs_posted=jobs_posted,
        jobs_active=jobs_active,
        rating=user.rating,
        total_reviews=user.total_reviews,
        wallet_balance=user.wallet_balance,
    )
