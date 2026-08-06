"""
Shared test fakes for the route test suites.

FakeAsyncSession stands in for SQLAlchemy's AsyncSession and FakeRedis for
redis.asyncio.Redis — the same "duck-typed stand-in" approach test_chatbot.py
uses for its FakeAsyncSession. These tests exercise route/service control
flow, not real SQL or Redis, and no OpenAI/Firebase call is ever live.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime
from sqlalchemy import inspect as sa_inspect

from app.models.application import Application
from app.models.enums import ApplicationStatus, JobType, SalaryType, UserType
from app.models.job import JobListing
from app.models.user import User


def apply_orm_defaults(obj: Any) -> Any:
    """
    Fill in any unset column on `obj` that has a Python-side mapped_column
    default (or, for plain DateTime server_default columns like
    created_at/updated_at, a current timestamp).

    A real flush against Postgres does this automatically — SQLAlchemy 2.0
    fetches server-generated defaults via INSERT...RETURNING for dialects
    that support it (postgresql does), so production code never sets these
    by hand. FakeAsyncSession.flush() is a no-op, so tests need this instead
    of duplicating every model's defaults in every test.
    """
    mapper = sa_inspect(obj.__class__)
    for prop in mapper.column_attrs:
        # prop.key is the Python attribute name (e.g. "message_metadata");
        # the underlying Column can have a different DB name (e.g.
        # "metadata") when mapped via mapped_column("metadata", ...) — using
        # column.key there would silently set the wrong attribute.
        attr = prop.key
        column = prop.columns[0]
        if getattr(obj, attr, None) is not None:
            continue
        if column.primary_key:
            # Every PK in this schema is a server-generated UUID (gen_random_uuid()).
            setattr(obj, attr, uuid.uuid4())
        elif column.default is not None:
            default = column.default
            if default.is_scalar:
                setattr(obj, attr, default.arg)
            elif default.is_callable:
                fn = default.arg
                try:
                    setattr(obj, attr, fn())
                except TypeError:
                    setattr(obj, attr, fn(None))
        elif column.server_default is not None and isinstance(column.type, DateTime):
            setattr(obj, attr, datetime.now(timezone.utc))
    return obj


def make_user(**overrides: Any) -> User:
    defaults = dict(id=uuid.uuid4(), phone_number="+923001234567", user_type=UserType.WORKER)
    defaults.update(overrides)
    return apply_orm_defaults(User(**defaults))


def make_job(employer: User, **overrides: Any) -> JobListing:
    defaults = dict(
        id=uuid.uuid4(),
        employer_id=employer.id,
        employer=employer,
        title_urdu="ڈرائیور درکار ہے",
        description_urdu="ایک تجربہ کار ڈرائیور درکار ہے۔",
        job_type=JobType.FULL_TIME,
        category="driver",
        salary_min=Decimal("30000"),
        salary_max=Decimal("40000"),
        salary_type=SalaryType.MONTHLY,
        location_city="Lahore",
        # The model has no server_default for this column (only the raw SQL
        # migration does) — see app/routes/jobs.py's create_job for why the
        # route computes this explicitly instead of relying on the DB.
        expires_at=datetime.now(timezone.utc) + timedelta(days=30),
    )
    defaults.update(overrides)
    return apply_orm_defaults(JobListing(**defaults))


def make_application(job: JobListing, worker: User, **overrides: Any) -> Application:
    defaults = dict(
        id=uuid.uuid4(),
        job_id=job.id,
        worker_id=worker.id,
        job=job,
        worker=worker,
        status=ApplicationStatus.PENDING,
    )
    defaults.update(overrides)
    return apply_orm_defaults(Application(**defaults))


class FakeScalarResult:
    def __init__(self, items: list) -> None:
        self._items = list(items)

    def first(self):
        return self._items[0] if self._items else None

    def all(self) -> list:
        return list(self._items)

    def one_or_none(self):
        return self.first()


class FakeResult:
    def __init__(self, items: list) -> None:
        self._items = list(items)

    def all(self) -> list:
        """For multi-entity selects (e.g. `select(Job, distance_expr)`), where
        SQLAlchemy returns Row tuples directly rather than through scalars()."""
        return list(self._items)

    def scalars(self) -> FakeScalarResult:
        return FakeScalarResult(self._items)

    def scalar_one_or_none(self):
        return self._items[0] if self._items else None

    def scalar_one(self):
        if not self._items:
            raise ValueError("FakeResult.scalar_one() called with no rows queued")
        return self._items[0]


class _FakeNestedTransaction:
    """Stands in for AsyncSession.begin_nested(). Set
    `session.raise_on_nested` to an exception instance before entering to
    simulate a concurrent-insert IntegrityError inside the savepoint."""

    def __init__(self, session: "FakeAsyncSession") -> None:
        self._session = session

    async def __aenter__(self) -> "_FakeNestedTransaction":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        pending = self._session.raise_on_nested
        if pending is not None:
            self._session.raise_on_nested = None
            raise pending
        return False


class FakeAsyncSession:
    """
    Minimal async-session double.

    `rows` seeds what execute() returns on every call. `rows_sequence`, if
    given, overrides that and returns one list per call (in order) — used to
    model a query returning something different the second time it runs
    (e.g. re-querying after losing a race on a unique constraint).
    `by_id` seeds what get() returns, keyed by primary key.
    """

    def __init__(
        self,
        rows: list | None = None,
        rows_sequence: list[list] | None = None,
        by_id: dict[Any, Any] | None = None,
    ) -> None:
        self.rows = list(rows or [])
        self._rows_sequence = [list(r) for r in rows_sequence] if rows_sequence is not None else None
        self.by_id = dict(by_id or {})
        self.added: list = []
        self.deleted: list = []
        self.flush_count = 0
        self.commit_count = 0
        self.rollback_count = 0
        self.raise_on_nested: Exception | None = None
        # Every statement passed to execute(), in order — lets a test assert
        # on the actual compiled SQL (e.g. an ilike pattern's wildcards)
        # instead of just the canned rows execute() returns.
        self.captured_stmts: list = []

    async def execute(self, stmt) -> FakeResult:
        self.captured_stmts.append(stmt)
        if self._rows_sequence is not None:
            items = self._rows_sequence.pop(0) if self._rows_sequence else []
            return FakeResult(items)
        return FakeResult(self.rows)

    def add(self, obj) -> None:
        self.added.append(obj)
        apply_orm_defaults(obj)
        if getattr(obj, "id", None) is not None:
            self.by_id[obj.id] = obj

    async def delete(self, obj) -> None:
        self.deleted.append(obj)
        self.by_id = {k: v for k, v in self.by_id.items() if v is not obj}

    async def flush(self) -> None:
        self.flush_count += 1

    async def commit(self) -> None:
        self.commit_count += 1

    async def rollback(self) -> None:
        self.rollback_count += 1

    async def get(self, _model, pk):
        return self.by_id.get(pk)

    def begin_nested(self) -> _FakeNestedTransaction:
        return _FakeNestedTransaction(self)


class FakeRedis:
    """In-memory stand-in for redis.asyncio.Redis — only the methods
    app/core/security.py actually calls."""

    def __init__(self) -> None:
        self.counters: dict[str, int] = {}
        self.keys: set[str] = set()

    async def incr(self, key: str) -> int:
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    async def expire(self, key: str, seconds: int) -> None:  # noqa: ARG002
        return None

    async def setex(self, key: str, seconds: int, value: str) -> None:  # noqa: ARG002
        self.keys.add(key)

    async def exists(self, key: str) -> int:
        return 1 if key in self.keys else 0
