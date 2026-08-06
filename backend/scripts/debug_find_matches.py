"""
Zero-cost diagnostic: calls services/matching.find_matches directly against
the seeded jobs (no OpenAI call at all) to check whether the empty
search_jobs result in the last chatbot run is a real matching-engine bug or
just a case of the model calling the tool with narrow arguments.

Run inside the api container:
    docker compose exec api python scripts/debug_find_matches.py
"""

from __future__ import annotations

import asyncio
import uuid

from app.core.database import AsyncSessionLocal
from app.models.enums import UserType
from app.models.user import User
from app.services.matching import find_matches

TEST_PHONE = f"+92300{uuid.uuid4().int % 10_000_000:07d}"


async def main() -> None:
    async with AsyncSessionLocal() as db:
        worker = User(
            phone_number=TEST_PHONE,
            firebase_uid=f"debug-{uuid.uuid4()}",
            user_type=UserType.WORKER,
            location_city="Lahore",
            skills=[{"name": "driving"}],
            experience_years=5,
        )
        db.add(worker)
        await db.flush()

        print("=== find_matches(city=None, skills=None) — worker profile only ===")
        matches = await find_matches(db, worker)
        _print(matches)

        print("\n=== find_matches(city='Lahore', skills=['driving']) — explicit args ===")
        matches = await find_matches(db, worker, city="Lahore", skills=["driving"])
        _print(matches)

        await db.rollback()


def _print(matches) -> None:
    if not matches:
        print("  (no matches)")
        return
    for job, score, reason in matches:
        print(f"  score={score:5.1f}  {job.location_city}/{job.location_area}  {job.title_urdu}  -- {reason}")


if __name__ == "__main__":
    asyncio.run(main())
