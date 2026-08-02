"""Mauqa.ai backend — MVP API.

Run locally:
    uvicorn main:app --reload --host 0.0.0.0 --port 8000

Storage is SQLite so there is nothing to install. When you outgrow it,
swap the connection for PostgreSQL using schema.sql, which already has
the full production schema.
"""

from __future__ import annotations

import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import assistant

DB_PATH = os.getenv("MAUQA_DB", "mauqa.db")

app = FastAPI(title="Mauqa.ai API", version="0.1.0")

# The phone connects over the local network during development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------- database


@contextmanager
def db() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


SEED_JOBS: list[dict[str, Any]] = [
    ("j1", "اسکول وین ڈرائیور", "School van driver", "driver", "گلبرگ", "لاہور", 35000, 40000, "monthly", 4.5, 2.4),
    ("j2", "پرسنل ڈرائیور", "Personal driver", "driver", "ڈی ایچ اے فیز ۵", "لاہور", 40000, 45000, "monthly", 4.2, 5.1),
    ("j3", "ڈیلیوری رائیڈر", "Delivery rider", "driver", "جوہر ٹاؤن", "لاہور", 30000, 38000, "monthly", 4.0, 3.2),
    ("j4", "الیکٹریشن", "Electrician", "electrician", "ماڈل ٹاؤن", "لاہور", 2000, 3000, "per_task", 4.6, 1.8),
    ("j5", "پلمبر", "Plumber", "plumber", "گارڈن ٹاؤن", "لاہور", 1500, 2500, "per_task", 4.3, 3.9),
    ("j6", "دیہاڑی مزدور", "Daily wage labourer", "labour", "شاہدرہ", "لاہور", 1000, 1400, "daily", 3.9, 6.5),
    ("j7", "دکان ہیلپر", "Shop helper", "helper", "اچھرہ", "لاہور", 22000, 26000, "monthly", 4.1, 1.2),
    ("j8", "گھر سے سلائی کا کام", "Home-based stitching", "home", "ٹاؤن شپ", "لاہور", 18000, 25000, "monthly", 4.4, 4.4),
]


def init_db() -> None:
    with db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                title_urdu TEXT NOT NULL,
                title_english TEXT NOT NULL,
                category TEXT NOT NULL,
                area TEXT NOT NULL,
                city TEXT NOT NULL,
                salary_min INTEGER NOT NULL,
                salary_max INTEGER NOT NULL,
                salary_type TEXT NOT NULL,
                employer_rating REAL NOT NULL,
                distance_km REAL NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS applications (
                id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                worker_name TEXT NOT NULL,
                worker_phone TEXT,
                ai_match_score INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL,
                FOREIGN KEY (job_id) REFERENCES jobs (id)
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                sender TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_category ON jobs (category);
            CREATE INDEX IF NOT EXISTS idx_applications_job ON applications (job_id);
            CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_messages (session_id);
            """
        )
        existing = conn.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"]
        if existing == 0:
            conn.executemany(
                """INSERT INTO jobs (id, title_urdu, title_english, category, area, city,
                                     salary_min, salary_max, salary_type, employer_rating, distance_km)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                SEED_JOBS,
            )


def load_jobs(category: str | None = None) -> list[dict[str, Any]]:
    query = "SELECT * FROM jobs WHERE is_active = 1"
    params: list[Any] = []
    if category:
        query += " AND category = ?"
        params.append(category)
    with db() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


@app.on_event("startup")
def on_startup() -> None:
    init_db()


# ----------------------------------------------------------------- schemas


class ChatRequest(BaseModel):
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    step: str = "name"
    message: str = ""
    profile: dict[str, str] = Field(default_factory=lambda: dict(assistant.EMPTY_PROFILE))


class ChatResponse(BaseModel):
    session_id: str
    messages: list[dict[str, Any]]
    quick_replies: list[str]
    next_step: str
    profile: dict[str, str]


class ApplicationRequest(BaseModel):
    job_id: str
    worker_name: str
    worker_phone: str | None = None
    profile: dict[str, str] = Field(default_factory=dict)


# ------------------------------------------------------------------ routes


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "mauqa-api"}


@app.get("/api/v1/chat/greeting", response_model=ChatResponse)
def chat_greeting() -> dict[str, Any]:
    reply = assistant.greeting()
    return {"session_id": str(uuid.uuid4()), **reply}


@app.post("/api/v1/chat/message", response_model=ChatResponse)
def chat_message(payload: ChatRequest) -> dict[str, Any]:
    jobs = load_jobs()
    reply = assistant.respond(payload.step, payload.message, payload.profile, jobs)

    now = datetime.now(timezone.utc).isoformat()
    with db() as conn:
        conn.execute(
            "INSERT INTO chat_messages (id, session_id, sender, content, created_at) VALUES (?, ?, ?, ?, ?)",
            (str(uuid.uuid4()), payload.session_id, "user", payload.message, now),
        )
        for message in reply["messages"]:
            if message.get("kind") == "text":
                conn.execute(
                    "INSERT INTO chat_messages (id, session_id, sender, content, created_at) VALUES (?, ?, ?, ?, ?)",
                    (str(uuid.uuid4()), payload.session_id, "ai", message["text"], now),
                )

    return {"session_id": payload.session_id, **reply}


@app.get("/api/v1/jobs")
def list_jobs(category: str | None = None) -> dict[str, Any]:
    jobs = load_jobs(category)
    return {"count": len(jobs), "results": jobs}


@app.get("/api/v1/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    with db() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return dict(row)


@app.get("/api/v1/jobs/recommended/for-profile")
def recommended(work: str = "", limit: int = 3) -> dict[str, Any]:
    """Top matches for a work category, using the same scoring as the app."""
    jobs = load_jobs()
    profile = {**assistant.EMPTY_PROFILE, "work": work}
    matches = assistant.match_jobs(jobs, profile, limit=limit)
    return {
        "count": len(matches),
        "results": [
            {**job, "ai_match_score": assistant.score_job(job, profile)} for job in matches
        ],
    }


@app.post("/api/v1/applications", status_code=201)
def create_application(payload: ApplicationRequest) -> dict[str, Any]:
    with db() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (payload.job_id,)).fetchone()
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")

        profile = {**assistant.EMPTY_PROFILE, **payload.profile}
        score = min(96, assistant.score_job(dict(job), profile) + 25)
        application_id = str(uuid.uuid4())
        conn.execute(
            """INSERT INTO applications (id, job_id, worker_name, worker_phone, ai_match_score, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
            (
                application_id,
                payload.job_id,
                payload.worker_name,
                payload.worker_phone,
                score,
                datetime.now(timezone.utc).isoformat(),
            ),
        )

    return {"id": application_id, "job_id": payload.job_id, "ai_match_score": score, "status": "pending"}


@app.get("/api/v1/applications")
def list_applications(worker_phone: str | None = None) -> dict[str, Any]:
    query = (
        "SELECT a.*, j.title_urdu, j.area FROM applications a "
        "JOIN jobs j ON j.id = a.job_id"
    )
    params: list[Any] = []
    if worker_phone:
        query += " WHERE a.worker_phone = ?"
        params.append(worker_phone)
    query += " ORDER BY a.created_at DESC"
    with db() as conn:
        rows = conn.execute(query, params).fetchall()
    return {"count": len(rows), "results": [dict(row) for row in rows]}
