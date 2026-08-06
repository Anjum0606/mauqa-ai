"""Pydantic schemas for the job_listings resource — mirrors app/models/job.py."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator

from app.models.enums import JobType, SalaryType
from app.schemas.base import ORMModel
from app.schemas.user import SkillIn


class JobCreate(BaseModel):
    title_urdu: str = Field(min_length=1, max_length=200)
    title_english: str | None = Field(default=None, max_length=200)
    description_urdu: str = Field(min_length=1)
    description_english: str | None = None

    job_type: JobType
    category: str = Field(min_length=1, max_length=60)

    salary_min: Decimal = Field(ge=0)
    salary_max: Decimal = Field(ge=0)
    salary_type: SalaryType = SalaryType.MONTHLY

    location_lat: float | None = Field(default=None, ge=-90, le=90)
    location_lng: float | None = Field(default=None, ge=-180, le=180)
    location_city: str = Field(min_length=1, max_length=80)
    location_area: str | None = Field(default=None, max_length=120)

    required_skills: list[SkillIn] = Field(default_factory=list)
    required_experience_years: int = Field(default=0, ge=0)
    expires_at: datetime | None = None

    @field_validator("salary_max")
    @classmethod
    def _max_not_below_min(cls, v: Decimal, info) -> Decimal:
        salary_min = info.data.get("salary_min")
        if salary_min is not None and v < salary_min:
            raise ValueError("salary_max must be >= salary_min")
        return v


class JobUpdate(BaseModel):
    title_urdu: str | None = Field(default=None, max_length=200)
    title_english: str | None = Field(default=None, max_length=200)
    description_urdu: str | None = None
    description_english: str | None = None
    job_type: JobType | None = None
    category: str | None = Field(default=None, max_length=60)
    salary_min: Decimal | None = Field(default=None, ge=0)
    salary_max: Decimal | None = Field(default=None, ge=0)
    salary_type: SalaryType | None = None
    location_lat: float | None = Field(default=None, ge=-90, le=90)
    location_lng: float | None = Field(default=None, ge=-180, le=180)
    location_city: str | None = Field(default=None, max_length=80)
    location_area: str | None = Field(default=None, max_length=120)
    required_skills: list[SkillIn] | None = None
    required_experience_years: int | None = Field(default=None, ge=0)
    is_active: bool | None = None
    expires_at: datetime | None = None


class JobRead(ORMModel):
    id: uuid.UUID
    employer_id: uuid.UUID
    title_urdu: str
    title_english: str | None
    description_urdu: str
    description_english: str | None
    job_type: JobType
    category: str
    salary_min: Decimal
    salary_max: Decimal
    salary_type: SalaryType
    salary_label_urdu: str
    location_lat: float | None
    location_lng: float | None
    location_city: str
    location_area: str | None
    required_skills: list[dict]
    required_experience_years: int
    is_active: bool
    is_verified: bool
    views_count: int
    applications_count: int
    employer_rating: Decimal
    employer_review_count: int
    created_at: datetime
    expires_at: datetime


class JobListItem(ORMModel):
    """Slimmer shape for GET /jobs list/search/nearby/recommended — no description body."""

    id: uuid.UUID
    title_urdu: str
    job_type: JobType
    category: str
    salary_label_urdu: str
    location_city: str
    location_area: str | None
    is_active: bool
    employer_rating: Decimal
    employer_review_count: int
    created_at: datetime


class RecommendedJob(BaseModel):
    """One entry of GET /jobs/recommended — a job plus why it matched."""

    job: JobListItem
    match_score: float
    match_reason: str


class NearbyJob(BaseModel):
    """One entry of GET /jobs/nearby — a job plus its distance from the search point."""

    job: JobListItem
    distance_km: float
