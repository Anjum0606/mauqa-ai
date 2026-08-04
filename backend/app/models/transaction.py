"""Transaction ORM model — the escrow ledger."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.enums import (
    JobType,
    PaymentMethod,
    TransactionStatus,
    TransactionType,
)


def _pg(enum_cls, name: str):
    return PGEnum(
        enum_cls,
        name=name,
        create_type=False,
        values_callable=lambda e: [m.value for m in e],
    )


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid()
    )

    # NULL from_user  -> money entering the platform (deposit)
    # NULL to_user    -> money leaving the platform (withdrawal) or commission
    from_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    to_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("job_listings.id", ondelete="SET NULL")
    )
    application_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("applications.id", ondelete="SET NULL")
    )

    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    commission_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), nullable=False, default=Decimal("0.00")
    )
    commission_percent: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00")
    )

    transaction_type: Mapped[TransactionType] = mapped_column(
        _pg(TransactionType, "transaction_type_enum"), nullable=False
    )
    payment_method: Mapped[PaymentMethod | None] = mapped_column(
        _pg(PaymentMethod, "payment_method_enum")
    )
    status: Mapped[TransactionStatus] = mapped_column(
        _pg(TransactionStatus, "transaction_status_enum"),
        nullable=False,
        default=TransactionStatus.PENDING,
    )

    payment_gateway_ref: Mapped[str | None] = mapped_column(String(128))
    failure_reason: Mapped[str | None] = mapped_column(Text)

    # Client-supplied. On 2G the app WILL retry a request it never saw answered;
    # this key turns the retry into a no-op instead of a double charge.
    idempotency_key: Mapped[str | None] = mapped_column(String(80), unique=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # ------------------------------------------------------------------
    @property
    def net_to_worker(self) -> Decimal:
        """What the worker actually receives after commission."""
        return self.amount - self.commission_amount

    @staticmethod
    def calculate_commission(
        amount: Decimal, job_type: JobType
    ) -> tuple[Decimal, Decimal]:
        """
        Return (commission_amount, commission_percent) for a payout.

        Rates differ by job type: gigs cost us the most in support and fraud
        handling, long-term placements the least.

        Rounded HALF_UP to 2dp — banker's rounding would systematically
        under-collect over millions of small PKR transactions.
        """
        rates = {
            JobType.GIG: Decimal("10.0"),
            JobType.SERVICE: Decimal("10.0"),
            JobType.DAILY_WAGE: Decimal("7.0"),
            JobType.PART_TIME: Decimal("7.0"),
            JobType.FULL_TIME: Decimal("5.0"),
        }
        percent = rates.get(job_type, Decimal("7.0"))
        commission = (amount * percent / Decimal("100")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        return commission, percent

    def __repr__(self) -> str:
        return f"<Transaction {self.transaction_type.value} {self.amount} {self.status.value}>"
