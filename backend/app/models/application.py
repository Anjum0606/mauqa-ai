"""Application ORM model — mirrors the `applications` table."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Numeric, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import ApplicationStatus

if TYPE_CHECKING:
    from app.models.job import JobListing
    from app.models.user import User


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        # Mirrors the DB constraint. One application per worker per job —
        # this is what makes one-tap apply safe to retry on a dropped 2G request.
        UniqueConstraint("job_id", "worker_id", name="uq_application_job_worker"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job_listings.id", ondelete="CASCADE"), nullable=False
    )
    worker_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    status: Mapped[ApplicationStatus] = mapped_column(
        PGEnum(
            ApplicationStatus,
            name="application_status_enum",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=ApplicationStatus.PENDING,
    )

    # Score produced by services/matching.py at apply time, 0-100.
    ai_match_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    # Short Urdu explanation shown to the employer, e.g.
    # "3 سال کا تجربہ، 2 کلومیٹر دور، مطلوبہ ہنر موجود"
    ai_match_reason: Mapped[str | None] = mapped_column(Text)

    employer_notes: Mapped[str | None] = mapped_column(Text)
    worker_notes: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    job: Mapped[JobListing] = relationship(back_populates="applications", lazy="joined")
    worker: Mapped[User] = relationship(back_populates="applications", lazy="joined")

    @property
    def is_terminal(self) -> bool:
        """True once no further status change is expected."""
        return self.status in {
            ApplicationStatus.REJECTED,
            ApplicationStatus.COMPLETED,
            ApplicationStatus.WITHDRAWN,
        }

    def __repr__(self) -> str:
        return f"<Application {self.id} {self.status.value}>"
