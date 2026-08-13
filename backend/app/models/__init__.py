"""
ORM models.

Import every model here so SQLAlchemy's mapper registry is fully populated
before any relationship is resolved. Alembic's autogenerate also relies on
this module having imported everything.
"""

from app.models.application import Application
from app.models.catalog import Review, SkillCourse
from app.models.chat import ChatMessage, ChatSession
from app.models.enums import (
    ApplicationStatus,
    JobType,
    Language,
    MessageType,
    PaymentMethod,
    PlanType,
    PrioritySegment,
    SalaryType,
    SenderType,
    SessionType,
    TransactionStatus,
    TransactionType,
    UserType,
)
from app.models.job import JobListing
from app.models.subscription import EmployerSubscription
from app.models.transaction import Transaction
from app.models.user import User

__all__ = [
    "Application",
    "ApplicationStatus",
    "ChatMessage",
    "ChatSession",
    "EmployerSubscription",
    "JobListing",
    "JobType",
    "Language",
    "MessageType",
    "PaymentMethod",
    "PlanType",
    "PrioritySegment",
    "Review",
    "SalaryType",
    "SenderType",
    "SessionType",
    "SkillCourse",
    "Transaction",
    "TransactionStatus",
    "TransactionType",
    "User",
    "UserType",
]
