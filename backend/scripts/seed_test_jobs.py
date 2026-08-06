"""
Seeds realistic test job listings into the dev database, for exercising the
matching engine (services/matching.py) and the chatbot's search_jobs tool by
hand alongside scripts/manual_chatbot_test.py.

NOT part of the automated pytest suite. Unlike manual_chatbot_test.py, this
COMMITS — the data is meant to persist so repeated manual chatbot runs have
something real to search against. Safe to re-run: each run creates a new
batch of employers with fresh random phone numbers, so it only adds rows,
never conflicts with a previous run.

Run inside the api container:
    docker compose exec api python scripts/seed_test_jobs.py
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.core.database import AsyncSessionLocal
from app.models.enums import JobType, SalaryType, UserType
from app.models.job import JobListing
from app.models.user import User

EXPIRES_AT = datetime.now(timezone.utc) + timedelta(days=30)


def _phone() -> str:
    return f"+92300{uuid.uuid4().int % 10_000_000:07d}"


def _employer(name_english: str, rating: str, total_reviews: int) -> User:
    return User(
        phone_number=_phone(),
        firebase_uid=f"seed-employer-{uuid.uuid4()}",
        user_type=UserType.EMPLOYER,
        name_english=name_english,
        rating=Decimal(rating),
        total_reviews=total_reviews,
        is_verified=True,
    )


async def main() -> None:
    async with AsyncSessionLocal() as db:
        employers = {
            # Ratings deliberately varied so the 4 Lahore driver jobs — which
            # are otherwise near-identical on skills/location — actually
            # separate in the final ranking via the rating component (15%).
            "gulberg": _employer("Ahmed Transport Services", "4.8", 12),
            "johar": _employer("Speedy Deliveries Pvt Ltd", "3.2", 5),
            "dha": _employer("Malik Family", "4.5", 20),
            "model_town": _employer("City School Lahore", "2.5", 3),
            "karachi": _employer("Rehman Electricals", "4.0", 8),
            "islamabad": _employer("Khan Household", "3.8", 6),
            "faisalabad": _employer("Al-Noor Textiles", "4.1", 15),
        }
        for emp in employers.values():
            db.add(emp)
        await db.flush()

        jobs = [
            # --- Lahore driver jobs — should match a Lahore driver search ---
            JobListing(
                employer_id=employers["gulberg"].id,
                title_urdu="نجی گاڑی کے لیے ڈرائیور درکار ہے",
                description_urdu="گھریلو استعمال کے لیے تجربہ کار ڈرائیور کی ضرورت ہے۔ صبح 8 بجے سے شام 6 بجے تک ڈیوٹی۔",
                job_type=JobType.FULL_TIME,
                category="driver",
                salary_min=Decimal("25000"),
                salary_max=Decimal("30000"),
                salary_type=SalaryType.MONTHLY,
                location_city="Lahore",
                location_area="Gulberg",
                required_skills=[{"name": "driving"}],
                required_experience_years=2,
                is_verified=True,
                expires_at=EXPIRES_AT,
            ),
            JobListing(
                employer_id=employers["johar"].id,
                title_urdu="کمپنی ڈیلیوری وین ڈرائیور درکار",
                description_urdu="ڈیلیوری وین چلانے کے لیے تجربہ کار ڈرائیور درکار ہے، شہر کے اندر روزانہ ڈیلیوری۔",
                job_type=JobType.FULL_TIME,
                category="driver",
                salary_min=Decimal("35000"),
                salary_max=Decimal("40000"),
                salary_type=SalaryType.MONTHLY,
                location_city="Lahore",
                location_area="Johar Town",
                required_skills=[{"name": "driving"}, {"name": "route knowledge"}],
                required_experience_years=3,
                is_verified=True,
                expires_at=EXPIRES_AT,
            ),
            JobListing(
                employer_id=employers["dha"].id,
                title_urdu="فیملی کے لیے ذاتی ڈرائیور درکار ہے",
                description_urdu="ایک اچھے خاندان کے لیے قابلِ اعتماد ذاتی ڈرائیور کی ضرورت ہے۔",
                job_type=JobType.FULL_TIME,
                category="driver",
                salary_min=Decimal("45000"),
                salary_max=Decimal("55000"),
                salary_type=SalaryType.MONTHLY,
                location_city="Lahore",
                location_area="DHA Phase 5",
                required_skills=[{"name": "driving"}],
                required_experience_years=5,
                is_verified=True,
                expires_at=EXPIRES_AT,
            ),
            JobListing(
                employer_id=employers["model_town"].id,
                title_urdu="سکول وین ڈرائیور درکار ہے",
                description_urdu="بچوں کو سکول لانے لے جانے کے لیے محتاط ڈرائیور درکار ہے۔",
                job_type=JobType.PART_TIME,
                category="driver",
                salary_min=Decimal("20000"),
                salary_max=Decimal("25000"),
                salary_type=SalaryType.MONTHLY,
                location_city="Lahore",
                location_area="Model Town",
                required_skills=[{"name": "driving"}, {"name": "heavy vehicle license"}],
                required_experience_years=1,
                is_verified=True,
                expires_at=EXPIRES_AT,
            ),
            # --- Other cities / other categories — should NOT match ---
            JobListing(
                employer_id=employers["karachi"].id,
                title_urdu="الیکٹریشن درکار ہے",
                description_urdu="گھر کی وائرنگ اور مرمت کے لیے تجربہ کار الیکٹریشن درکار ہے۔",
                job_type=JobType.GIG,
                category="electrician",
                salary_min=Decimal("800"),
                salary_max=Decimal("1500"),
                salary_type=SalaryType.DAILY,
                location_city="Karachi",
                location_area="Gulshan-e-Iqbal",
                required_skills=[{"name": "electrical wiring"}],
                required_experience_years=3,
                is_verified=True,
                expires_at=EXPIRES_AT,
            ),
            JobListing(
                employer_id=employers["islamabad"].id,
                title_urdu="گھریلو ملازمہ درکار ہے",
                description_urdu="گھر کی صفائی اور کھانا پکانے کے لیے قابلِ اعتماد ملازمہ درکار ہے۔",
                job_type=JobType.PART_TIME,
                category="maid",
                salary_min=Decimal("15000"),
                salary_max=Decimal("20000"),
                salary_type=SalaryType.MONTHLY,
                location_city="Islamabad",
                location_area="F-8",
                required_skills=[{"name": "cooking"}, {"name": "cleaning"}],
                required_experience_years=2,
                is_verified=True,
                expires_at=EXPIRES_AT,
            ),
            JobListing(
                employer_id=employers["faisalabad"].id,
                title_urdu="سیکورٹی گارڈ درکار ہے",
                description_urdu="فیکٹری کی حفاظت کے لیے رات کی شفٹ میں سیکورٹی گارڈ درکار ہے۔",
                job_type=JobType.FULL_TIME,
                category="guard",
                salary_min=Decimal("22000"),
                salary_max=Decimal("26000"),
                salary_type=SalaryType.MONTHLY,
                location_city="Faisalabad",
                location_area="Industrial Area",
                required_skills=[{"name": "security"}],
                required_experience_years=1,
                is_verified=True,
                expires_at=EXPIRES_AT,
            ),
        ]
        for job in jobs:
            db.add(job)

        await db.commit()

        print(f"Seeded {len(employers)} employers and {len(jobs)} jobs.\n")
        for job in jobs:
            print(
                f"  [{job.category:11s}] {job.location_city:10s} "
                f"{(job.location_area or ''):15s} Rs {job.salary_min:,.0f}-{job.salary_max:,.0f} "
                f"| {job.title_urdu}"
            )


if __name__ == "__main__":
    asyncio.run(main())
