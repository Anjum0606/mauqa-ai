"""
Manual, one-off live test of ChatbotService against the real OpenAI API.

NOT part of the automated pytest suite — that suite mocks OpenAI entirely
(see tests/test_chatbot.py) and must stay that way. This script is for
eyeballing an actual model reply by hand.

Run inside the api container:
    docker compose exec api python scripts/manual_chatbot_test.py

Makes exactly one call to service.send() — one real OpenAI request, plus
the one follow-up request send() itself makes if the model calls a tool.
Not a loop. All DB writes happen inside a transaction that is rolled back
at the end, so no test data is left in the database.
"""

from __future__ import annotations

import asyncio
import json
import uuid

from app.core.database import AsyncSessionLocal
from app.models.chat import ChatSession
from app.models.enums import SessionType, UserType
from app.models.user import User
from app.services.chatbot import ChatbotService

TEST_MESSAGE = "mujhe driver ki naukri chahiye Lahore mein"


async def main() -> None:
    async with AsyncSessionLocal() as db:
        user = User(
            phone_number=f"+92300{uuid.uuid4().int % 10_000_000:07d}",
            firebase_uid=f"manual-test-{uuid.uuid4()}",
            user_type=UserType.WORKER,
            location_city="Lahore",
            skills=[{"name": "driving"}],
            experience_years=5,
        )
        db.add(user)
        await db.flush()

        session = ChatSession(user_id=user.id, session_type=SessionType.JOB_SEARCH)
        db.add(session)
        await db.flush()

        service = ChatbotService()

        # Log which tools the model actually invoked, and with what
        # arguments, without touching chatbot.py — shadow the bound method
        # on this one instance.
        called_tools: list[tuple[str, dict]] = []
        original_run_tool_calls = service._run_tool_calls

        async def _logging_run_tool_calls(tool_calls, db_, user_):
            for tc in tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {"<unparseable>": tc.function.arguments}
                called_tools.append((tc.function.name, args))
            return await original_run_tool_calls(tool_calls, db_, user_)

        service._run_tool_calls = _logging_run_tool_calls

        print(f"Test worker: Lahore, skills=driving, 5 years experience")
        print(f"Sending: {TEST_MESSAGE!r}\n")

        response = await service.send(db, user, session, TEST_MESSAGE)

        if called_tools:
            print("Tool calls made:")
            for name, args in called_tools:
                print(f"  {name}({args})")
        else:
            print("Tool calls made: (none)")
        print("\nReply:")
        print(response.reply)
        print("\nJob cards:", len(response.job_cards))
        for card in response.job_cards:
            print(
                f"  - {card.title_urdu} | {card.salary_label_urdu} | "
                f"{card.location_city} | score={card.match_score} | {card.match_reason}"
            )
        print("\nQuick replies:", response.quick_replies)
        print("Tokens used:", response.tokens_used)

        await db.rollback()  # leave no test data behind


if __name__ == "__main__":
    asyncio.run(main())
