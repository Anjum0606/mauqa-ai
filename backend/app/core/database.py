"""
Database engine and session management.

Uses SQLAlchemy 2.0 async style throughout. Every request gets its own session
via the get_db() dependency; the session is committed on success and rolled
back on any exception, then always closed.
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    """Base class every ORM model inherits from."""


engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    # Pool sizing matters: each Cloud Run / GCE instance holds its own pool,
    # and Postgres has a hard connection cap. Keep this conservative.
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,      # silently reconnects after Postgres restarts
    pool_recycle=1800,       # recycle connections every 30 min
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,  # lets us read model attrs after commit
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI dependency. Usage:

        @router.get("/jobs")
        async def list_jobs(db: AsyncSession = Depends(get_db)):
            ...
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
