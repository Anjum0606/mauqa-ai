"""EmployerSubscription ORM model — mirrors the `employer_subscriptions` table."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, func
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import PlanType

if TYPE_CHECKING:
    from app.models.user import User


def _pg(enum_cls, name: str):
    """Shorthand for a Postgres enum that already exists in the DB."""
    return PGEnum(
        enum_cls,
        name=name,
        create_type=False,
        values_callable=lambda e: [m.value for m in e],
    )


class EmployerSubscription(Base):
    __tablename__ = "employer_subscriptions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )

    plan_type: Mapped[PlanType] = mapped_column(
        _pg(PlanType, "plan_type_enum"), nullable=False, default=PlanType.FREE
    )
    # NULL = unlimited (business tier). Free/professional numeric limits (5/20)
    # are set by app/services/subscriptions.py at row-creation time, not a
    # DB default — there's no per-tier default expressible in a single column.
    post_limit: Mapped[int | None] = mapped_column(Integer)
    posts_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Reset monthly by a lazy check-on-read in app/services/subscriptions.py,
    # not a scheduled job — see that module's docstring for why.
    billing_period_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="subscription", lazy="joined")

    @property
    def posts_remaining(self) -> int | None:
        """None means unlimited (business tier)."""
        if self.post_limit is None:
            return None
        return max(self.post_limit - self.posts_used, 0)

    def __repr__(self) -> str:
        return f"<EmployerSubscription {self.user_id} {self.plan_type.value}>"
