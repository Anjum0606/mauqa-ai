"""Shared Pydantic building blocks used across app/schemas/*."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

# Pakistan E.164 mobile numbers only: +92 followed by 10 digits, e.g. +923001234567.
PHONE_NUMBER_PATTERN = r"^\+92\d{10}$"


class ORMModel(BaseModel):
    """Base for response schemas read directly off a SQLAlchemy ORM instance."""

    model_config = ConfigDict(from_attributes=True)
