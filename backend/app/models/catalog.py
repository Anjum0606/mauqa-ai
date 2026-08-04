"""SkillCourse and Review ORM models."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal


from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import Language


class SkillCourse(Base):
    """Training courses recommended by the skill-gap analyzer."""

    __tablename__ = "skill_courses"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    title_urdu: Mapped[str] = mapped_column(String(200), nullable=False)
    title_english: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)

    # DigiSkills, TEVTA, NAVTTC, Coursera...
    provider_name: Mapped[str | None] = mapped_column(String(120))
    provider_url: Mapped[str | None] = mapped_column(Text)

    skill_tags: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    duration_weeks: Mapped[int | None] = mapped_column(SmallInteger)

    cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    is_free: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    language: Mapped[Language] = mapped_column(
        PGEnum(
            Language,
            name="language_enum",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=Language.URDU,
    )

    rating: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=Decimal("0.00"))
    enrollment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    @property
    def tag_set(self) -> set[str]:
        return {str(t).strip().lower() for t in (self.skill_tags or [])}

    def __repr__(self) -> str:
        return f"<SkillCourse {self.title_urdu!r}>"


class Review(Base):
    """
    Two-way review. A DB trigger recalculates users.rating whenever a row
    here changes, so never update users.rating by hand.
    """

    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint("reviewer_id <> reviewed_user_id", name="reviews_no_self"),
        UniqueConstraint(
            "reviewer_id", "reviewed_user_id", "job_id", name="uq_review_per_job"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    reviewer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reviewed_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job_listings.id", ondelete="SET NULL")
    )

    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    review_text: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def __repr__(self) -> str:
        return f"<Review {self.rating}/5>"
