"""Pydantic schemas for the users resource — mirrors app/models/user.py."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import Language, UserType
from app.schemas.base import PHONE_NUMBER_PATTERN, ORMModel


class SkillIn(BaseModel):
    """One entry of the skills JSONB array, as submitted by a client."""

    name: str = Field(min_length=1, max_length=80)
    name_urdu: str | None = Field(default=None, max_length=80)
    level: str | None = Field(default=None, max_length=40)
    years: int | None = Field(default=None, ge=0, le=70)


class UserCreate(BaseModel):
    """Body for POST /users — profile creation after OTP verification."""

    phone_number: str = Field(pattern=PHONE_NUMBER_PATTERN)
    firebase_uid: str = Field(min_length=1, max_length=128)
    user_type: UserType = UserType.WORKER
    name_urdu: str | None = Field(default=None, max_length=120)
    name_english: str | None = Field(default=None, max_length=120)
    location_city: str | None = Field(default=None, max_length=80)
    preferred_language: Language = Language.URDU


class UserUpdate(BaseModel):
    """Body for PATCH /users/{id} — every field optional, only sent fields change."""

    name_urdu: str | None = Field(default=None, max_length=120)
    name_english: str | None = Field(default=None, max_length=120)
    profile_photo_url: str | None = None
    skills: list[SkillIn] | None = None
    experience_years: int | None = Field(default=None, ge=0, le=70)
    location_lat: float | None = Field(default=None, ge=-90, le=90)
    location_lng: float | None = Field(default=None, ge=-180, le=180)
    location_city: str | None = Field(default=None, max_length=80)
    location_area: str | None = Field(default=None, max_length=120)
    expected_salary_min: Decimal | None = Field(default=None, ge=0)
    expected_salary_max: Decimal | None = Field(default=None, ge=0)
    preferred_job_types: list[str] | None = None
    education_level: str | None = Field(default=None, max_length=60)
    languages: list[str] | None = None
    preferred_language: Language | None = None
    fcm_token: str | None = None
    device_info: dict | None = None

    @field_validator("expected_salary_max")
    @classmethod
    def _max_not_below_min(cls, v: Decimal | None, info) -> Decimal | None:
        salary_min = info.data.get("expected_salary_min")
        if v is not None and salary_min is not None and v < salary_min:
            raise ValueError("expected_salary_max must be >= expected_salary_min")
        return v


class SkillAdd(BaseModel):
    """Body for POST /users/{id}/skills."""

    skill: SkillIn


class SkillRemove(BaseModel):
    """Body for DELETE /users/{id}/skills — matched by name, case-insensitive."""

    name: str = Field(min_length=1, max_length=80)


class UserRead(ORMModel):
    id: uuid.UUID
    phone_number: str
    name_urdu: str | None
    name_english: str | None
    profile_photo_url: str | None
    user_type: UserType
    skills: list[dict]
    experience_years: int
    location_lat: float | None
    location_lng: float | None
    location_city: str | None
    location_area: str | None
    expected_salary_min: Decimal | None
    expected_salary_max: Decimal | None
    preferred_job_types: list[str]
    education_level: str | None
    languages: list[str]
    rating: Decimal
    total_reviews: int
    wallet_balance: Decimal
    is_verified: bool
    preferred_language: Language
    created_at: datetime
    last_active_at: datetime


class UserStats(BaseModel):
    """Response for GET /users/{id}/stats — dashboard summary, not a DB mirror."""

    applications_total: int
    applications_pending: int
    applications_hired: int
    jobs_posted: int
    jobs_active: int
    rating: Decimal
    total_reviews: int
    wallet_balance: Decimal
