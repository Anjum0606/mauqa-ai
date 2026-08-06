"""Pydantic schemas for the transactions (escrow ledger) resource — mirrors
app/models/transaction.py. No routes use these yet; payments are last on the
build plan (see CLAUDE.md), but the shapes are defined now so the ledger can
be read/written consistently once JazzCash/EasyPaisa integration begins."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.models.enums import (
    PaymentMethod,
    TransactionStatus,
    TransactionType,
)
from app.schemas.base import ORMModel


class TransactionCreate(BaseModel):
    """A deposit or withdrawal initiated by a user."""

    amount: Decimal = Field(gt=0)
    transaction_type: TransactionType
    payment_method: PaymentMethod
    job_id: uuid.UUID | None = None
    application_id: uuid.UUID | None = None
    # Client-supplied so a retried request on a dropped 2G connection
    # doesn't double-charge — see transactions.idempotency_key.
    idempotency_key: str = Field(min_length=1, max_length=80)


class TransactionRead(ORMModel):
    id: uuid.UUID
    from_user_id: uuid.UUID | None
    to_user_id: uuid.UUID | None
    job_id: uuid.UUID | None
    application_id: uuid.UUID | None
    amount: Decimal
    commission_amount: Decimal
    commission_percent: Decimal
    transaction_type: TransactionType
    payment_method: PaymentMethod | None
    status: TransactionStatus
    payment_gateway_ref: str | None
    failure_reason: str | None
    created_at: datetime
    completed_at: datetime | None
