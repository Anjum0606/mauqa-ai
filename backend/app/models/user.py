"""User ORM model — mirrors the `users` table."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.enums import Language, PrioritySegment, UserType

if TYPE_CHECKING:  # avoids circular imports at runtime
    from app.models.application import Application
    from app.models.chat import ChatSession
    from app.models.job import JobListing
    from app.models.subscription import EmployerSubscription


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )

    # --- Identity ---
    # Phone is the only credential. Always stored E.164: +923001234567
    phone_number: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    firebase_uid: Mapped[str | None] = mapped_column(String(128), unique=True)

    name_urdu: Mapped[str | None] = mapped_column(String(120))
    name_english: Mapped[str | None] = mapped_column(String(120))
    profile_photo_url: Mapped[str | None] = mapped_column(Text)

    user_type: Mapped[UserType] = mapped_column(
        # create_type=False: the SQL migration already created this type.
        PGEnum(UserType, name="user_type_enum", create_type=False, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=UserType.WORKER,
    )

    # --- Profile ---
    # [{"name": "electrician", "name_urdu": "الیکٹریشن", "level": "intermediate", "years": 3}]
    skills: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    experience_years: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)

    location_lat: Mapped[float | None] = mapped_column(Float)
    location_lng: Mapped[float | None] = mapped_column(Float)
    location_city: Mapped[str | None] = mapped_column(String(80))
    location_area: Mapped[str | None] = mapped_column(String(120))

    expected_salary_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    expected_salary_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))

    preferred_job_types: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    education_level: Mapped[str | None] = mapped_column(String(60))
    languages: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=lambda: ["urdu"])

    # Worker category from the phased launch — not an account tier. Nullable:
    # existing workers stay unset until they (or the matching pipeline) set one.
    priority_segment: Mapped[PrioritySegment | None] = mapped_column(
        PGEnum(
            PrioritySegment,
            name="priority_segment_enum",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
    )

    # --- Reputation ---
    rating: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False, default=Decimal("0.00"))
    total_reviews: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # --- Money ---
    # NUMERIC, never float. Maintained by the payment service inside a transaction.
    wallet_balance: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )

    # --- Trust & safety ---
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_banned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cnic_encrypted: Mapped[bytes | None] = mapped_column(LargeBinary)
    # SHA-256 of the CNIC: lets fraud checks find duplicate identities
    # without ever decrypting the real number.
    cnic_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    signup_ip: Mapped[str | None] = mapped_column(INET)

    # --- Device ---
    fcm_token: Mapped[str | None] = mapped_column(Text)
    device_info: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    preferred_language: Mapped[Language] = mapped_column(
        PGEnum(Language, name="language_enum", create_type=False, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=Language.URDU,
    )

    # --- Timestamps (updated_at is maintained by a DB trigger) ---
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    last_active_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    # --- Relationships ---
    posted_jobs: Mapped[list[JobListing]] = relationship(
        back_populates="employer", cascade="all, delete-orphan", lazy="raise"
    )
    applications: Mapped[list[Application]] = relationship(
        back_populates="worker", cascade="all, delete-orphan", lazy="raise"
    )
    chat_sessions: Mapped[list[ChatSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="raise"
    )
    subscription: Mapped[EmployerSubscription | None] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="raise"
    )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @property
    def display_name(self) -> str:
        """Name to show in the UI, preferring Urdu, never blank."""
        return self.name_urdu or self.name_english or "صارف"

    @property
    def skill_names(self) -> set[str]:
        """Lowercased skill names — used by the matching algorithm."""
        return {
            str(s.get("name", "")).strip().lower()
            for s in (self.skills or [])
            if s.get("name")
        }

    @property
    def has_location(self) -> bool:
        return self.location_lat is not None and self.location_lng is not None

    def __repr__(self) -> str:
        return f"<User {self.phone_number} ({self.user_type.value})>"
