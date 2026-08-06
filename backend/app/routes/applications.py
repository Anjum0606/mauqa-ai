"""Application routes: apply, list, status update, ai-score."""

from __future__ import annotations

import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.application import Application
from app.models.job import JobListing
from app.models.user import User
from app.schemas.application import (
    ApplicationAIScore,
    ApplicationCreate,
    ApplicationRead,
    ApplicationStatusUpdate,
    ApplicationWithJob,
)
from app.services.matching import score_job

router = APIRouter(prefix="/applications", tags=["applications"])

ERROR_APPLICATION_NOT_FOUND = {
    "error": "application_not_found",
    "message_urdu": "درخواست نہیں ملی۔",
    "message_english": "Application not found.",
}
ERROR_JOB_NOT_FOUND = {
    "error": "job_not_found",
    "message_urdu": "نوکری نہیں ملی۔",
    "message_english": "Job not found.",
}
ERROR_JOB_NOT_ACTIVE = {
    "error": "job_not_active",
    "message_urdu": "یہ نوکری اب دستیاب نہیں ہے۔",
    "message_english": "This job is no longer available.",
}
ERROR_CANNOT_APPLY_OWN_JOB = {
    "error": "cannot_apply_own_job",
    "message_urdu": "آپ اپنی ہی پوسٹ کردہ نوکری کے لیے درخواست نہیں دے سکتے۔",
    "message_english": "You can't apply to your own job listing.",
}
ERROR_NOT_JOB_OWNER = {
    "error": "forbidden",
    "message_urdu": "صرف آجر درخواست کی حیثیت بدل سکتا ہے۔",
    "message_english": "Only the job's employer can update an application's status.",
}
ERROR_NOT_YOUR_APPLICATION = {
    "error": "forbidden",
    "message_urdu": "آپ کو اجازت نہیں ہے۔",
    "message_english": "You don't have permission to view this.",
}


async def _get_application_or_404(db: AsyncSession, application_id: uuid.UUID) -> Application:
    # Application.job and Application.worker are both lazy="joined" on the
    # model, so this comes back with both already loaded — no extra queries.
    application = await db.get(Application, application_id)
    if application is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=ERROR_APPLICATION_NOT_FOUND)
    return application


@router.post("", response_model=ApplicationRead)
async def apply_to_job(
    body: ApplicationCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApplicationRead:
    """
    200, not 201 — this mirrors chatbot.py's _tool_apply_job: applying is a
    one-tap action that must be safe to retry on a dropped 2G connection, so
    a repeat call returns the existing application instead of erroring.
    """
    job = await db.get(JobListing, body.job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=ERROR_JOB_NOT_FOUND)
    if not job.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=ERROR_JOB_NOT_ACTIVE)
    if job.employer_id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=ERROR_CANNOT_APPLY_OWN_JOB)

    score, reason = score_job(current_user, job)
    application = Application(
        job_id=job.id,
        worker_id=current_user.id,
        worker_notes=body.worker_notes,
        ai_match_score=Decimal(str(round(score, 2))),
        ai_match_reason=reason,
    )

    try:
        # A savepoint, not the whole transaction — losing the race against
        # a duplicate apply must not roll back anything else this request
        # has already done.
        async with db.begin_nested():
            db.add(application)
    except IntegrityError:
        stmt = select(Application).where(
            Application.job_id == job.id, Application.worker_id == current_user.id
        )
        existing = (await db.execute(stmt)).scalars().first()
        if existing is None:
            raise
        return ApplicationRead.model_validate(existing)

    await db.flush()
    return ApplicationRead.model_validate(application)


@router.get("", response_model=list[ApplicationWithJob])
async def list_my_applications(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ApplicationWithJob]:
    stmt = (
        select(Application)
        .where(Application.worker_id == current_user.id)
        .order_by(Application.created_at.desc())
    )
    applications = (await db.execute(stmt)).scalars().all()
    return [ApplicationWithJob.model_validate(a) for a in applications]


@router.patch("/{application_id}/status", response_model=ApplicationRead)
async def update_application_status(
    application_id: uuid.UUID,
    body: ApplicationStatusUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApplicationRead:
    application = await _get_application_or_404(db, application_id)
    if application.job.employer_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_NOT_JOB_OWNER)

    application.status = body.status
    if body.employer_notes is not None:
        application.employer_notes = body.employer_notes

    await db.flush()
    return ApplicationRead.model_validate(application)


@router.get("/{application_id}/ai-score", response_model=ApplicationAIScore)
async def get_application_ai_score(
    application_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ApplicationAIScore:
    """Recomputes a fresh score — the applicant or the job's employer may
    both want to see current fit, e.g. after the worker's profile changed."""
    application = await _get_application_or_404(db, application_id)
    if current_user.id not in (application.worker_id, application.job.employer_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_NOT_YOUR_APPLICATION)

    score, reason = score_job(application.worker, application.job)
    return ApplicationAIScore(application_id=application.id, score=round(score, 2), reason=reason)
