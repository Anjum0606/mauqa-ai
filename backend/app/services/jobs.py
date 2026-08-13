"""
Job-listing creation.

Extracted out of app/routes/jobs.py so the WhatsApp job-posting flow
(app/routes/whatsapp.py) can create a job_listings row the exact same way
the in-app "POST /jobs" route does, instead of duplicating the employer
check and the expires_at fallback.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import UserType
from app.models.job import JobListing
from app.models.user import User
from app.schemas.job import JobCreate

ERROR_NOT_AN_EMPLOYER = {
    "error": "not_an_employer",
    "message_urdu": "صرف آجر نوکری پوسٹ کر سکتے ہیں۔",
    "message_english": "Only employers can post jobs.",
}

DEFAULT_JOB_EXPIRY_DAYS = 30


async def create_job_listing(db: AsyncSession, employer: User, data: JobCreate) -> JobListing:
    if employer.user_type not in (UserType.EMPLOYER, UserType.BOTH):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=ERROR_NOT_AN_EMPLOYER)

    job_data = data.model_dump()
    if job_data["expires_at"] is None:
        # The ORM column has no server_default declared (only the raw SQL
        # migration does), so SQLAlchemy can't eager-fetch a DB-generated
        # value back after flush — compute it here instead.
        job_data["expires_at"] = datetime.now(timezone.utc) + timedelta(
            days=DEFAULT_JOB_EXPIRY_DAYS
        )

    job = JobListing(employer_id=employer.id, employer=employer, **job_data)
    db.add(job)
    await db.flush()
    return job
