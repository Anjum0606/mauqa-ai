"""
Job routes: create, list with filters, /nearby, /recommended, get, patch,
delete, applicants.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.database import get_db
from app.core.search import city_ilike, loose_ilike
from app.core.security import get_current_user
from app.models.application import Application
from app.models.enums import JobType, UserType
from app.models.job import JobListing
from app.models.user import User
from app.schemas.application import ApplicationWithWorker
from app.schemas.job import JobCreate, JobListItem, JobRead, JobUpdate, NearbyJob, RecommendedJob
from app.services.matching import find_matches

router = APIRouter(prefix="/jobs", tags=["jobs"])

ERROR_JOB_NOT_FOUND = {
    "error": "job_not_found",
    "message_urdu": "نوکری نہیں ملی۔",
    "message_english": "Job not found.",
}
ERROR_NOT_YOUR_JOB = {
    "error": "forbidden",
    "message_urdu": "یہ آپ کی نوکری نہیں ہے۔",
    "message_english": "This isn't your job listing.",
}
ERROR_NOT_AN_EMPLOYER = {
    "error": "not_an_employer",
    "message_urdu": "صرف آجر نوکری پوسٹ کر سکتے ہیں۔",
    "message_english": "Only employers can post jobs.",
}

_NEARBY_RADIUS_KM_MAX = 100
_LIST_LIMIT_MAX = 100
_DEFAULT_JOB_EXPIRY_DAYS = 30


def _ensure_employer(current_user: User) -> None:
    if current_user.user_type not in (UserType.EMPLOYER, UserType.BOTH):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_NOT_AN_EMPLOYER)


def _ensure_owns_job(job: JobListing, current_user: User) -> None:
    if job.employer_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_NOT_YOUR_JOB)


async def _get_job_or_404(db: AsyncSession, job_id: uuid.UUID) -> JobListing:
    job = await db.get(JobListing, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=ERROR_JOB_NOT_FOUND)
    return job


@router.post("", response_model=JobRead, status_code=status.HTTP_201_CREATED)
async def create_job(
    body: JobCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JobRead:
    _ensure_employer(current_user)

    job_data = body.model_dump()
    if job_data["expires_at"] is None:
        # The ORM column has no server_default declared (only the raw SQL
        # migration does), so SQLAlchemy can't eager-fetch a DB-generated
        # value back after flush — compute it here instead.
        job_data["expires_at"] = datetime.now(timezone.utc) + timedelta(days=_DEFAULT_JOB_EXPIRY_DAYS)

    job = JobListing(employer_id=current_user.id, employer=current_user, **job_data)
    db.add(job)
    await db.flush()
    return JobRead.model_validate(job)


@router.get("", response_model=list[JobListItem])
async def list_jobs(
    db: AsyncSession = Depends(get_db),
    city: str | None = None,
    job_type: JobType | None = None,
    category: str | None = None,
    salary_min: Decimal | None = Query(default=None, ge=0),
    limit: int = Query(default=20, ge=1, le=_LIST_LIMIT_MAX),
    offset: int = Query(default=0, ge=0),
) -> list[JobListItem]:
    stmt = (
        select(JobListing)
        .where(JobListing.is_active.is_(True), JobListing.is_flagged.is_(False))
        .order_by(JobListing.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if city:
        stmt = stmt.where(city_ilike(JobListing.location_city, city))
    if job_type is not None:
        stmt = stmt.where(JobListing.job_type == job_type)
    if category:
        stmt = stmt.where(loose_ilike(JobListing.category, category))
    if salary_min is not None:
        stmt = stmt.where(JobListing.salary_max >= salary_min)

    jobs = (await db.execute(stmt)).scalars().all()
    return [JobListItem.model_validate(job) for job in jobs]


@router.get("/nearby", response_model=list[NearbyJob])
async def nearby_jobs(
    db: AsyncSession = Depends(get_db),
    lat: float = Query(ge=-90, le=90),
    lng: float = Query(ge=-180, le=180),
    radius_km: float = Query(default=15, gt=0, le=_NEARBY_RADIUS_KM_MAX),
    limit: int = Query(default=20, ge=1, le=_LIST_LIMIT_MAX),
) -> list[NearbyJob]:
    """Radius search using the earthdistance extension — earth_box(...) @> ...
    lets Postgres use idx_jobs_earth (a GIST index) to pre-filter candidates
    before the exact earth_distance() check, instead of scanning every row."""
    search_point = func.ll_to_earth(lat, lng)
    job_point = func.ll_to_earth(JobListing.location_lat, JobListing.location_lng)
    distance_m = func.earth_distance(search_point, job_point)
    radius_m = radius_km * 1000

    stmt = (
        select(JobListing, distance_m.label("distance_m"))
        .where(
            JobListing.is_active.is_(True),
            JobListing.is_flagged.is_(False),
            JobListing.location_lat.isnot(None),
            JobListing.location_lng.isnot(None),
            func.earth_box(search_point, radius_m).op("@>")(job_point),
            distance_m <= radius_m,
        )
        .order_by(distance_m)
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    return [
        NearbyJob(job=JobListItem.model_validate(job), distance_km=round(distance_m / 1000, 2))
        for job, distance_m in rows
    ]


@router.get("/recommended", response_model=list[RecommendedJob])
async def recommended_jobs(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    city: str | None = None,
    job_type: JobType | None = None,
    salary_min: Decimal | None = Query(default=None, ge=0),
    limit: int = Query(default=5, ge=1, le=20),
) -> list[RecommendedJob]:
    matches = await find_matches(
        db, current_user, city=city, salary_min=salary_min, job_type=job_type, limit=limit
    )
    return [
        RecommendedJob(job=JobListItem.model_validate(job), match_score=score, match_reason=reason)
        for job, score, reason in matches
    ]


@router.get("/{job_id}", response_model=JobRead)
async def get_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> JobRead:
    job = await _get_job_or_404(db, job_id)
    job.views_count += 1
    await db.flush()
    return JobRead.model_validate(job)


@router.patch("/{job_id}", response_model=JobRead)
async def update_job(
    job_id: uuid.UUID,
    body: JobUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> JobRead:
    job = await _get_job_or_404(db, job_id)
    _ensure_owns_job(job, current_user)

    for field_name, value in body.model_dump(exclude_unset=True).items():
        setattr(job, field_name, value)

    await db.flush()
    return JobRead.model_validate(job)


@router.delete("/{job_id}")
async def delete_job(
    job_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    """Soft delete (is_active = False), not a row delete — applications
    already submitted for this job must stay intact for both sides'
    history, and a hard delete would CASCADE-remove them."""
    job = await _get_job_or_404(db, job_id)
    _ensure_owns_job(job, current_user)

    job.is_active = False
    await db.flush()
    return {"status": "ok"}


@router.get("/{job_id}/applicants", response_model=list[ApplicationWithWorker])
async def list_applicants(
    job_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ApplicationWithWorker]:
    job = await _get_job_or_404(db, job_id)
    _ensure_owns_job(job, current_user)

    stmt = (
        select(Application)
        .where(Application.job_id == job_id)
        .options(joinedload(Application.worker))
        .order_by(Application.ai_match_score.desc().nulls_last())
    )
    applications = (await db.execute(stmt)).scalars().all()
    return [ApplicationWithWorker.model_validate(app) for app in applications]
