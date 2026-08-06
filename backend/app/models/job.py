"""JobListing ORM model — mirrors the `job_listings` table."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import JobType, SalaryType

if TYPE_CHECKING:
    from app.models.application import Application
    from app.models.user import User


def _pg(enum_cls, name: str):
    """Shorthand for a Postgres enum that already exists in the DB."""
    return PGEnum(
        enum_cls,
        name=name,
        create_type=False,
        values_callable=lambda e: [m.value for m in e],
    )


class JobListing(Base):
    __tablename__ = "job_listings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    employer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    title_urdu: Mapped[str] = mapped_column(String(200), nullable=False)
    title_english: Mapped[str | None] = mapped_column(String(200))
    description_urdu: Mapped[str] = mapped_column(Text, nullable=False)
    description_english: Mapped[str | None] = mapped_column(Text)

    job_type: Mapped[JobType] = mapped_column(_pg(JobType, "job_type_enum"), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False)

    salary_min: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    salary_max: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    salary_type: Mapped[SalaryType] = mapped_column(
        _pg(SalaryType, "salary_type_enum"), nullable=False, default=SalaryType.MONTHLY
    )

    location_lat: Mapped[float | None] = mapped_column(Float)
    location_lng: Mapped[float | None] = mapped_column(Float)
    location_city: Mapped[str] = mapped_column(String(80), nullable=False)
    location_area: Mapped[str | None] = mapped_column(String(120))

    required_skills: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    required_experience_years: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0
    )

    # Cached OpenAI embedding of title+description, stored as a JSON float array.
    # Swap the column to pgvector's `vector(1536)` once the extension is available.
    embedding: Mapped[list[float] | None] = mapped_column(JSONB)

    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_flagged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    views_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    applications_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    employer: Mapped[User] = relationship(back_populates="posted_jobs", lazy="joined")
    applications: Mapped[list[Application]] = relationship(
        back_populates="job", cascade="all, delete-orphan", lazy="raise"
    )

    # ------------------------------------------------------------------
    @property
    def required_skill_names(self) -> set[str]:
        return {
            str(s.get("name", "")).strip().lower()
            for s in (self.required_skills or [])
            if s.get("name")
        }

    @property
    def salary_label_urdu(self) -> str:
        """e.g. 'روپے 40,000 - 55,000 ماہانہ' — used on job cards."""
        unit = {
            SalaryType.MONTHLY: "ماہانہ",
            SalaryType.DAILY: "روزانہ",
            SalaryType.HOURLY: "فی گھنٹہ",
            SalaryType.PER_TASK: "فی کام",
        }[self.salary_type]
        return f"روپے {self.salary_min:,.0f} - {self.salary_max:,.0f} {unit}"

    @property
    def employer_rating(self) -> Decimal:
        """Fake job ads are common enough that the employer's rating is a
        worker's main trust signal — surfaced on every job card."""
        return self.employer.rating

    @property
    def employer_review_count(self) -> int:
        return self.employer.total_reviews

    def __repr__(self) -> str:
        return f"<JobListing {self.title_urdu!r} {self.location_city}>"
