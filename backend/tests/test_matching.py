"""
Tests for app.services.matching.

Uses lightweight stand-ins for User/JobListing rather than real ORM
instances — score_job() is pure business logic over a handful of
attributes, and testing it this way keeps these tests independent of a
database/session (matching.py's model imports are only for type hints).
"""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services import matching


class FakeUser:
    def __init__(self, skills=None, lat=None, lng=None, city=None, exp_min=None, exp_max=None):
        self._skills = skills or []
        self.location_lat = lat
        self.location_lng = lng
        self.location_city = city
        self.expected_salary_min = exp_min
        self.expected_salary_max = exp_max

    @property
    def skill_names(self):
        return {s.strip().lower() for s in self._skills}

    @property
    def has_location(self):
        return self.location_lat is not None and self.location_lng is not None


class FakeJob:
    def __init__(
        self,
        required_skills=None,
        lat=None,
        lng=None,
        city=None,
        salary_min=Decimal("0"),
        salary_max=Decimal("0"),
        employer_rating=Decimal("0"),
        category="",
    ):
        self._required = required_skills or []
        self.location_lat = lat
        self.location_lng = lng
        self.location_city = city
        self.salary_min = salary_min
        self.salary_max = salary_max
        self.employer = SimpleNamespace(rating=employer_rating)
        self.category = category

    @property
    def required_skill_names(self):
        return {s.strip().lower() for s in self._required}


def test_near_perfect_match_scores_high():
    worker = FakeUser(
        skills=["driver"], lat=24.86, lng=67.01,
        exp_min=Decimal("30000"), exp_max=Decimal("50000"),
    )
    job = FakeJob(
        required_skills=["driver"], lat=24.88, lng=67.03,
        salary_min=Decimal("35000"), salary_max=Decimal("45000"),
        employer_rating=Decimal("4.8"),
    )
    score, reason = matching.score_job(worker, job)
    # 40 (skills) + 25 (location <5km) + 20 (salary fully overlaps) + 14.4 (4.8/5 rating)
    assert score == pytest.approx(99.4)
    assert matching.REASON_SKILLS_ALL in reason
    assert matching.REASON_SALARY_MEETS_OR_EXCEEDS in reason
    assert matching.REASON_RATING_GOOD in reason


def test_no_overlap_scores_zero_but_still_explains_why():
    worker = FakeUser(
        skills=["electrician"], lat=24.86, lng=67.01,
        exp_min=Decimal("60000"), exp_max=Decimal("80000"),
    )
    job = FakeJob(
        required_skills=["driver"], lat=31.55, lng=74.35,
        salary_min=Decimal("20000"), salary_max=Decimal("25000"),
        employer_rating=Decimal("0"),
    )
    score, reason = matching.score_job(worker, job)
    assert score == 0.0
    assert matching.REASON_SKILLS_NONE in reason
    assert matching.REASON_SALARY_TOO_LOW in reason


def test_missing_coordinates_falls_back_to_city_match():
    worker = FakeUser(skills=[], city="Lahore")
    job = FakeJob(
        required_skills=[], city="Lahore",
        salary_min=Decimal("20000"), salary_max=Decimal("30000"),
        employer_rating=Decimal("5.0"),
    )
    score, _ = matching.score_job(worker, job)
    assert score == 100.0


def test_missing_coordinates_city_mismatch_scores_zero_location():
    worker = FakeUser(city="Lahore")
    job = FakeJob(city="Karachi")
    location_score, reason = matching._score_location(worker, job)
    assert location_score == 0.0
    assert reason == matching.REASON_LOCATION_CITY_MISMATCH


def test_missing_coordinates_city_match_normalizes_embellishment():
    """Regression test: a search override like 'Lahore, Pakistan' fed into
    worker.location_city must still score full marks against a job plainly
    stored as 'Lahore' — this is the second half of the same bug the SQL
    filter fix addressed (find_matches's candidate query returning the
    right rows isn't enough if scoring then zeroes their location
    component right back out via an exact-match check)."""
    worker = FakeUser(city="Lahore, Pakistan")
    job = FakeJob(city="Lahore")
    location_score, reason = matching._score_location(worker, job)
    assert location_score == matching.LOCATION_WEIGHT
    assert reason == matching.REASON_LOCATION_CITY_MATCH.format(city="Lahore")


def test_missing_coordinates_city_match_rejects_short_fragment_false_positive():
    """Plain substring matching was tried first and rejected for exactly
    this: "Kot" is a substring of Sialkot, Kotri, and Kot Addu — three
    real, unrelated Pakistani cities — so a worker/search city of "Kot"
    must NOT score a location match against a job in Sialkot."""
    worker = FakeUser(city="Kot")
    job = FakeJob(city="Sialkot")
    location_score, reason = matching._score_location(worker, job)
    assert location_score == 0.0
    assert reason == matching.REASON_LOCATION_CITY_MISMATCH


def test_salary_zero_when_worker_minimum_exceeds_job_maximum():
    worker = FakeUser(skills=["maid"], exp_min=Decimal("50000"), exp_max=Decimal("60000"))
    job = FakeJob(
        required_skills=["maid"], salary_min=Decimal("20000"), salary_max=Decimal("25000"),
        employer_rating=Decimal("3.0"),
    )
    score, reason = matching._score_salary(worker, job)
    assert score == 0.0
    assert reason == matching.REASON_SALARY_TOO_LOW


def test_salary_no_ceiling_is_full_marks_when_job_meets_minimum():
    worker = FakeUser(exp_min=Decimal("20000"), exp_max=None)
    job = FakeJob(salary_min=Decimal("25000"), salary_max=Decimal("40000"))
    score, _ = matching._score_salary(worker, job)
    assert score == matching.SALARY_WEIGHT


def test_salary_job_range_fully_inside_worker_range_is_full_marks():
    """A job whose narrower pay range sits entirely inside what the worker
    asked for should score full marks, not be penalized for being narrower
    than the worker's window."""
    worker = FakeUser(exp_min=Decimal("30000"), exp_max=Decimal("50000"))
    job = FakeJob(salary_min=Decimal("35000"), salary_max=Decimal("45000"))
    score, reason = matching._score_salary(worker, job)
    assert score == matching.SALARY_WEIGHT
    assert reason == matching.REASON_SALARY_MEETS_OR_EXCEEDS


def test_salary_partial_overlap_gives_partial_credit():
    worker = FakeUser(exp_min=Decimal("30000"), exp_max=Decimal("40000"))
    job = FakeJob(salary_min=Decimal("35000"), salary_max=Decimal("50000"))
    score, reason = matching._score_salary(worker, job)
    # overlap [35000,40000] = 5000, smaller range (worker's) = 10000 -> 50%
    assert score == pytest.approx(matching.SALARY_WEIGHT * 0.5)
    assert reason == matching.REASON_SALARY_PARTIAL


def test_skills_partial_overlap_gives_proportional_credit():
    worker = FakeUser(skills=["driver", "cook"])
    job = FakeJob(required_skills=["driver", "cook", "guard", "cleaner"])
    score, reason = matching._score_skills(worker, job)
    assert score == pytest.approx(matching.SKILLS_WEIGHT * 0.5)
    assert reason == matching.REASON_SKILLS_PARTIAL.format(matched=2, required=4)


def test_skills_no_requirements_is_full_marks():
    worker = FakeUser(skills=[])
    job = FakeJob(required_skills=[])
    score, reason = matching._score_skills(worker, job)
    assert score == matching.SKILLS_WEIGHT
    assert reason == ""


def test_skills_no_exact_overlap_falls_back_to_category_match():
    """Regression test: a worker (or a tool-calling model) names the job
    itself ('driver') rather than the internal duty-tag vocabulary jobs are
    actually stored with ('driving') — this is exactly what happened live,
    search_jobs returning zero matches for a worker asking for driver jobs
    while active driver jobs existed, because 'driver' was never a member of
    any job's required_skill_names. A category match should count as full
    marks, not be silently invisible."""
    worker = FakeUser(skills=["driver"])
    job = FakeJob(required_skills=["driving"], category="driver")
    score, reason = matching._score_skills(worker, job)
    assert score == matching.SKILLS_WEIGHT
    assert reason == matching.REASON_SKILLS_ALL


def test_skills_no_exact_overlap_and_no_category_match_scores_zero():
    """The category fallback must not become a substring/loose match — an
    unrelated skill and an unrelated category both failing to match should
    still score zero, same as before the fallback existed."""
    worker = FakeUser(skills=["electrician"])
    job = FakeJob(required_skills=["driving"], category="driver")
    score, reason = matching._score_skills(worker, job)
    assert score == 0.0
    assert reason == matching.REASON_SKILLS_NONE


def test_location_full_marks_within_five_km():
    worker = FakeUser(lat=0.0, lng=0.0)
    job = FakeJob(lat=0.0, lng=0.01)  # ~1.1km at the equator
    score, _ = matching._score_location(worker, job)
    assert score == matching.LOCATION_WEIGHT


def test_location_zero_marks_beyond_thirty_km():
    worker = FakeUser(lat=0.0, lng=0.0)
    job = FakeJob(lat=0.0, lng=1.0)  # ~111km at the equator
    score, reason = matching._score_location(worker, job)
    assert score == 0.0
    distance_km = matching._haversine_km(0.0, 0.0, 0.0, 1.0)
    assert reason == matching.REASON_LOCATION_FAR.format(distance=distance_km)


def test_location_midpoint_distance_gives_half_credit():
    worker = FakeUser(lat=0.0, lng=0.0)
    mid_km = (matching.LOCATION_FULL_MARKS_KM + matching.LOCATION_ZERO_MARKS_KM) / 2
    lng_offset = mid_km / 111.0  # ~1 degree of longitude at the equator
    job = FakeJob(lat=0.0, lng=lng_offset)
    score, _ = matching._score_location(worker, job)
    assert score == pytest.approx(matching.LOCATION_WEIGHT * 0.5, abs=0.5)


def test_rating_below_threshold_has_no_praise_reason():
    job = FakeJob(employer_rating=Decimal("2.0"))
    score, reason = matching._score_rating(job)
    assert score == pytest.approx(matching.RATING_WEIGHT * 0.4)
    assert reason == ""


# ---------------------------------------------------------------------------
# find_matches — the DB-backed search path used by chatbot.py's search_jobs
# ---------------------------------------------------------------------------


class _CapturingSession:
    """Records the statement find_matches builds, without touching a real
    database — lets a test assert on the compiled SQL (e.g. an ilike
    pattern's wildcards) instead of just canned rows."""

    def __init__(self):
        self.captured_stmt = None

    async def execute(self, stmt):
        self.captured_stmt = stmt
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))


@pytest.mark.asyncio
async def test_find_matches_city_filter_normalizes_before_exact_match():
    """Regression test: a tool-calling model saying 'Lahore, Pakistan' must
    still match a plain 'Lahore' listing (this is exactly what happened
    live: search_jobs returned nothing despite matching listings existing),
    but the filter must not become a bare substring match to get there —
    see app/core/search.py's city_ilike/normalize_city for why a naive
    substring match ("Kot" hitting Sialkot/Kotri) was rejected."""
    from sqlalchemy.dialects import postgresql

    session = _CapturingSession()
    worker = FakeUser(city="Lahore")

    await matching.find_matches(session, worker, city="Lahore, Pakistan")

    compiled = str(
        session.captured_stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "'Lahore'" in compiled  # normalized down to the bare city name
    assert "%" not in compiled  # exact match, not a substring/wildcard match
