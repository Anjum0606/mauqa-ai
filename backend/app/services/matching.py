"""
Job matching engine.

score_job() is the only public entry point: given a worker and a job, it
returns a 0-100 fit score plus a short Urdu explanation for the employer's
applicant list (mirrors the shape of applications.ai_match_reason).
"""

from __future__ import annotations

import math
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.config import settings
from app.core.search import city_ilike, city_matches
from app.models.enums import JobType
from app.models.job import JobListing
from app.models.user import User

# Weights sum to 100.
SKILLS_WEIGHT = 40.0
LOCATION_WEIGHT = 25.0
SALARY_WEIGHT = 20.0
RATING_WEIGHT = 15.0

LOCATION_FULL_MARKS_KM = 5.0
LOCATION_ZERO_MARKS_KM = 30.0
EARTH_RADIUS_KM = 6371.0

# Named so a reason can be verified by which constant is referenced, not by
# eyeballing Urdu glyphs in a diff or terminal.
REASON_SKILLS_ALL = "تمام مطلوبہ ہنر موجود"
REASON_SKILLS_NONE = "مطلوبہ ہنر میل نہیں کھاتے"
REASON_SKILLS_PARTIAL = "{matched}/{required} مطلوبہ ہنر موجود"
REASON_LOCATION_CLOSE = "صرف {distance:.1f} کلومیٹر دور"
REASON_LOCATION_FAR = "{distance:.0f} کلومیٹر دور، بہت فاصلہ"
REASON_LOCATION_CITY_MATCH = "{city} میں"
REASON_LOCATION_CITY_MISMATCH = "شہر مختلف ہے"
REASON_SALARY_TOO_LOW = "متوقع تنخواہ سے کم معاوضہ"
REASON_SALARY_MEETS_OR_EXCEEDS = "معاوضہ توقع کے مطابق یا زیادہ"
REASON_SALARY_PARTIAL = "معاوضہ جزوی طور پر توقع کے مطابق"
REASON_RATING_GOOD = "آجر کی اچھی درجہ بندی"
REASON_NONE = "کوئی خاص مماثلت نہیں"


def score_job(worker: User, job: JobListing) -> tuple[float, str]:
    """
    Score how well `job` fits `worker`.

    Returns (score, reason) where score is 0-100 and reason is a short
    Urdu string combining whichever factors were notable, e.g.
    "تمام مطلوبہ ہنر موجود، صرف 2.0 کلومیٹر دور".
    """
    skills_score, skills_reason = _score_skills(worker, job)
    location_score, location_reason = _score_location(worker, job)
    salary_score, salary_reason = _score_salary(worker, job)
    rating_score, rating_reason = _score_rating(job)

    total = skills_score + location_score + salary_score + rating_score
    reasons = [r for r in (skills_reason, location_reason, salary_reason, rating_reason) if r]
    reason = "، ".join(reasons) if reasons else REASON_NONE

    return round(total, 2), reason


def _score_skills(worker: User, job: JobListing) -> tuple[float, str]:
    required = job.required_skill_names
    if not required:
        # Nothing specific required — full marks, nothing worth praising.
        return SKILLS_WEIGHT, ""

    matched = worker.skill_names & required
    if not matched:
        # A worker/search rarely names the exact duty-tag vocabulary jobs
        # are stored with (e.g. "driving") — they name the job itself
        # ("driver"). Case-insensitive exact match against the job's
        # category, same match-exactly-not-substring approach as city
        # names in app/core/search.py, so "driver" doesn't also match
        # every job that happens to mention driving in passing.
        if job.category.strip().lower() in worker.skill_names:
            return SKILLS_WEIGHT, REASON_SKILLS_ALL
        return 0.0, REASON_SKILLS_NONE

    fraction = len(matched) / len(required)
    score = SKILLS_WEIGHT * fraction
    if fraction >= 1.0:
        return score, REASON_SKILLS_ALL
    return score, REASON_SKILLS_PARTIAL.format(matched=len(matched), required=len(required))


def _score_location(worker: User, job: JobListing) -> tuple[float, str]:
    if worker.has_location and job.location_lat is not None and job.location_lng is not None:
        distance_km = _haversine_km(
            worker.location_lat, worker.location_lng, job.location_lat, job.location_lng
        )
        if distance_km <= LOCATION_FULL_MARKS_KM:
            return LOCATION_WEIGHT, REASON_LOCATION_CLOSE.format(distance=distance_km)
        if distance_km >= LOCATION_ZERO_MARKS_KM:
            return 0.0, REASON_LOCATION_FAR.format(distance=distance_km)

        span = LOCATION_ZERO_MARKS_KM - LOCATION_FULL_MARKS_KM
        fraction = 1 - (distance_km - LOCATION_FULL_MARKS_KM) / span
        return LOCATION_WEIGHT * fraction, REASON_LOCATION_CLOSE.format(distance=distance_km)

    # Missing coordinates on one or both sides — fall back to city match.
    # Normalized-exact, not substring — see app/core/search.py's
    # city_matches: a search override like "Lahore, Pakistan" must still
    # match a job plainly stored as "Lahore", but "Kot" must not match
    # Sialkot or Kotri.
    if city_matches(worker.location_city, job.location_city):
        return LOCATION_WEIGHT, REASON_LOCATION_CITY_MATCH.format(city=job.location_city)
    return 0.0, REASON_LOCATION_CITY_MISMATCH


def _score_salary(worker: User, job: JobListing) -> tuple[float, str]:
    """
    Range-overlap scoring against the worker's expected [min, max].

    A missing worker min is treated as "no floor" (0); a missing worker max
    is treated as "no ceiling" — a job paying at or above the worker's
    minimum is then a full match, since there's no expressed upper limit to
    fall short of.

    Overlap is normalized against the *smaller* of the two ranges, not the
    worker's range alone — otherwise a job whose entire (narrow) range sits
    inside the worker's (wide) expected range would score below full marks,
    even though every salary the job could offer satisfies the worker.
    """
    w_min = worker.expected_salary_min
    w_max = worker.expected_salary_max
    if w_min is None and w_max is None:
        # No stated preference at all — nothing to penalize against.
        return SALARY_WEIGHT, ""

    j_min = float(job.salary_min)
    j_max = float(job.salary_max)
    w_min_f = float(w_min) if w_min is not None else 0.0

    if w_min_f > j_max:
        return 0.0, REASON_SALARY_TOO_LOW

    if w_max is None:
        return SALARY_WEIGHT, REASON_SALARY_MEETS_OR_EXCEEDS

    w_max_f = float(w_max)
    if j_min >= w_max_f:
        # Job pays at or above the worker's ideal ceiling — better than asked.
        return SALARY_WEIGHT, REASON_SALARY_MEETS_OR_EXCEEDS

    worker_range = w_max_f - w_min_f
    job_range = j_max - j_min
    if worker_range <= 0 or job_range <= 0:
        # One side names an exact figure, and it falls inside the other's
        # range (guaranteed by the two boundary checks above both failing).
        return SALARY_WEIGHT, REASON_SALARY_MEETS_OR_EXCEEDS

    overlap = min(w_max_f, j_max) - max(w_min_f, j_min)
    fraction = min(1.0, max(0.0, overlap) / min(worker_range, job_range))
    if fraction >= 1.0:
        return SALARY_WEIGHT, REASON_SALARY_MEETS_OR_EXCEEDS
    return SALARY_WEIGHT * fraction, REASON_SALARY_PARTIAL


def _score_rating(job: JobListing) -> tuple[float, str]:
    fraction = float(job.employer.rating) / 5.0
    score = RATING_WEIGHT * fraction
    reason = REASON_RATING_GOOD if fraction >= 0.8 else ""
    return score, reason


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in km between two lat/lng points."""
    r_lat1, r_lng1, r_lat2, r_lng2 = (math.radians(v) for v in (lat1, lng1, lat2, lng2))
    d_lat = r_lat2 - r_lat1
    d_lng = r_lng2 - r_lng1
    a = math.sin(d_lat / 2) ** 2 + math.cos(r_lat1) * math.cos(r_lat2) * math.sin(d_lng / 2) ** 2
    return EARTH_RADIUS_KM * 2 * math.asin(math.sqrt(a))


# ============================================================================
# Search — DB-backed entry point used by chatbot.py's search_jobs tool.
# ============================================================================

_CANDIDATE_POOL_SIZE = 200  # score at most this many active jobs per search


class _SearchProfile:
    """
    Wraps a worker's stored profile with optional per-search overrides, so
    an explicit search ("find me driving jobs in Multan") can be scored
    without mutating the worker's real row in the session.

    Implements the same duck-typed interface score_job() expects
    (skill_names, has_location, location_lat/lng, location_city,
    expected_salary_min/max) — see tests/test_matching.py's FakeUser for
    the same pattern.
    """

    def __init__(
        self,
        worker: User,
        *,
        skills: list[str] | None = None,
        city: str | None = None,
        salary_min: Decimal | float | None = None,
    ) -> None:
        self._worker = worker
        self._skills_override = {s.strip().lower() for s in skills} if skills else None
        self._city_override = city
        self._salary_min_override = Decimal(str(salary_min)) if salary_min is not None else None

    @property
    def skill_names(self) -> set[str]:
        if self._skills_override is not None:
            return self._skills_override
        return self._worker.skill_names

    @property
    def has_location(self) -> bool:
        # A city override means we're searching somewhere other than the
        # worker's saved coordinates — fall back to city-name matching.
        return self._city_override is None and self._worker.has_location

    @property
    def location_lat(self) -> float | None:
        return None if self._city_override else self._worker.location_lat

    @property
    def location_lng(self) -> float | None:
        return None if self._city_override else self._worker.location_lng

    @property
    def location_city(self) -> str | None:
        return self._city_override or self._worker.location_city

    @property
    def expected_salary_min(self) -> Decimal | None:
        if self._salary_min_override is not None:
            return self._salary_min_override
        return self._worker.expected_salary_min

    @property
    def expected_salary_max(self) -> Decimal | None:
        return self._worker.expected_salary_max


async def find_matches(
    db: AsyncSession,
    worker: User,
    *,
    skills: list[str] | None = None,
    city: str | None = None,
    salary_min: Decimal | float | None = None,
    job_type: JobType | None = None,
    limit: int = 5,
) -> list[tuple[JobListing, float, str]]:
    """
    Find and score active job listings for `worker`.

    `skills`/`city`/`salary_min` are optional overrides from an explicit
    chat search — when omitted, the worker's stored profile is used.
    Returns up to `limit` (job, score, reason) tuples that scored at or
    above settings.MIN_MATCH_SCORE, best first.
    """
    stmt = (
        select(JobListing)
        .where(JobListing.is_active.is_(True), JobListing.is_flagged.is_(False))
        .options(joinedload(JobListing.employer))
        .order_by(JobListing.created_at.desc())
        .limit(_CANDIDATE_POOL_SIZE)
    )
    if city:
        stmt = stmt.where(city_ilike(JobListing.location_city, city))
    if job_type is not None:
        stmt = stmt.where(JobListing.job_type == job_type)
    if salary_min is not None:
        stmt = stmt.where(JobListing.salary_max >= Decimal(str(salary_min)))

    candidates = (await db.execute(stmt)).scalars().all()

    search_profile = _SearchProfile(worker, skills=skills, city=city, salary_min=salary_min)
    scored = [(job, *score_job(search_profile, job)) for job in candidates]
    matches = [t for t in scored if t[1] >= settings.MIN_MATCH_SCORE]
    matches.sort(key=lambda t: t[1], reverse=True)
    return matches[:limit]
