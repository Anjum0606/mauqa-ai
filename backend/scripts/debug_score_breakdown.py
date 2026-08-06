"""
Zero-cost diagnostic (no OpenAI calls, pure DB + Python): scores every
active job against a test worker (Lahore, driving, 5 years experience) and
prints the per-factor breakdown — skills/location/salary/rating — using
services/matching.py's own scoring functions directly, so nothing here can
drift from what find_matches actually does.

Also separately checks the exact-match behavior of the city filter used by
both matching.find_matches() and routes/jobs.py's list endpoint
(`JobListing.location_city.ilike(city)`, with no % wildcards) against a
few plausible near-miss city strings, since that's a suspected fragility.

Run inside the api container:
    docker compose exec api python scripts/debug_score_breakdown.py
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.core.database import AsyncSessionLocal
from app.models.enums import UserType
from app.models.job import JobListing
from app.models.user import User
from app.services.matching import _score_location, _score_rating, _score_salary, _score_skills


async def main() -> None:
    async with AsyncSessionLocal() as db:
        worker = User(
            phone_number=f"+92300{uuid.uuid4().int % 10_000_000:07d}",
            firebase_uid=f"debug-{uuid.uuid4()}",
            user_type=UserType.WORKER,
            location_city="Lahore",
            skills=[{"name": "driving"}],
            experience_years=5,
        )
        db.add(worker)
        await db.flush()

        await _print_score_breakdown(db, worker)
        await _print_city_filter_check(db)

        await db.rollback()


async def _print_score_breakdown(db, worker: User) -> None:
    stmt = (
        select(JobListing)
        .where(JobListing.is_active.is_(True), JobListing.is_flagged.is_(False))
        .options(joinedload(JobListing.employer))
        .order_by(JobListing.created_at.asc())
    )
    jobs = (await db.execute(stmt)).scalars().all()

    print("=== Per-factor score breakdown: all active jobs vs. test worker ===")
    print("(worker: Lahore, skills=[driving], no salary preference, no GPS)\n")
    header = f"{'category':11s} {'city':10s} {'skills':>7s} {'loc':>6s} {'salary':>7s} {'rating':>7s} {'TOTAL':>7s}  title"
    print(header)
    print("-" * len(header))

    for job in jobs:
        skills_score, skills_reason = _score_skills(worker, job)
        location_score, location_reason = _score_location(worker, job)
        salary_score, salary_reason = _score_salary(worker, job)
        rating_score, rating_reason = _score_rating(job)
        total = skills_score + location_score + salary_score + rating_score

        print(
            f"{job.category:11s} {job.location_city:10s} "
            f"{skills_score:7.1f} {location_score:6.1f} {salary_score:7.1f} {rating_score:7.1f} "
            f"{total:7.1f}  {job.title_urdu}"
        )
        print(
            f"{'':11s} {'':10s} "
            f"skills={skills_reason or '-'!r} location={location_reason or '-'!r} "
            f"salary={salary_reason or '-'!r} rating={rating_reason or '-'!r}"
        )

    print("\n(MIN_MATCH_SCORE cutoff for find_matches is 60.0 by default)")


async def _print_city_filter_check(db) -> None:
    print("\n=== City filter exact-match check (ilike, no wildcards) ===")
    candidates = ["Lahore", "lahore", "LAHORE", "Lahore ", " Lahore", "Lahore, Pakistan", "Lahore City"]
    for city in candidates:
        stmt = select(func.count()).select_from(JobListing).where(
            JobListing.location_city.ilike(city.strip()),
            JobListing.is_active.is_(True),
        )
        count = (await db.execute(stmt)).scalar_one()
        print(f"  city={city!r:22s} .strip()={city.strip()!r:16s} -> {count} row(s) matched")


if __name__ == "__main__":
    asyncio.run(main())
