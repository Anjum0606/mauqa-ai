"""Pydantic schemas for the applications resource — mirrors app/models/application.py."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.enums import ApplicationStatus
from app.schemas.base import ORMModel
from app.schemas.job import JobListItem
from app.schemas.user import UserRead


class ApplicationCreate(BaseModel):
    """Body for POST /applications — the worker is always the current user."""

    job_id: uuid.UUID
    worker_notes: str | None = None


class ApplicationStatusUpdate(BaseModel):
    """Body for PATCH /applications/{id}/status — employer-side moderation."""

    status: ApplicationStatus
    employer_notes: str | None = None


class ApplicationRead(ORMModel):
    id: uuid.UUID
    job_id: uuid.UUID
    worker_id: uuid.UUID
    status: ApplicationStatus
    ai_match_score: Decimal | None
    ai_match_reason: str | None
    employer_notes: str | None
    worker_notes: str | None
    created_at: datetime
    updated_at: datetime


class ApplicationWithJob(ApplicationRead):
    """Used by GET /applications for a worker — each row needs its job's basics."""

    job: JobListItem


class ApplicationWithWorker(ApplicationRead):
    """Used by GET /jobs/{id}/applicants — each row needs the applicant's profile."""

    worker: UserRead


class ApplicationAIScore(BaseModel):
    """Response for GET /applications/{id}/ai-score — a fresh score, not necessarily saved."""

    application_id: uuid.UUID
    score: float = Field(ge=0, le=100)
    reason: str
