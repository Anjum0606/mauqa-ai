"""
Python mirrors of the PostgreSQL ENUM types created in 001_initial_schema.sql
and 002_employer_subscriptions.sql.

The values here MUST match the SQL exactly. If you add a value, add it in both
places (SQL: ALTER TYPE ... ADD VALUE) or inserts will fail.
"""

from enum import Enum


class UserType(str, Enum):
    WORKER = "worker"
    EMPLOYER = "employer"
    BOTH = "both"


class Language(str, Enum):
    URDU = "urdu"
    ENGLISH = "english"


class JobType(str, Enum):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    DAILY_WAGE = "daily_wage"
    GIG = "gig"
    SERVICE = "service"


class SalaryType(str, Enum):
    MONTHLY = "monthly"
    DAILY = "daily"
    HOURLY = "hourly"
    PER_TASK = "per_task"


class ApplicationStatus(str, Enum):
    PENDING = "pending"
    VIEWED = "viewed"
    SHORTLISTED = "shortlisted"
    HIRED = "hired"
    REJECTED = "rejected"
    COMPLETED = "completed"
    WITHDRAWN = "withdrawn"


class TransactionType(str, Enum):
    PAYMENT = "payment"
    COMMISSION = "commission"
    WITHDRAWAL = "withdrawal"
    DEPOSIT = "deposit"
    REFUND = "refund"


class PaymentMethod(str, Enum):
    JAZZCASH = "jazzcash"
    EASYPAISA = "easypaisa"
    BANK = "bank"
    WALLET = "wallet"


class TransactionStatus(str, Enum):
    PENDING = "pending"
    HELD = "held"
    COMPLETED = "completed"
    FAILED = "failed"
    REFUNDED = "refunded"
    CANCELLED = "cancelled"


class SessionType(str, Enum):
    ONBOARDING = "onboarding"
    JOB_SEARCH = "job_search"
    SUPPORT = "support"
    SKILL_ADVICE = "skill_advice"
    WHATSAPP_JOB_POST = "whatsapp_job_post"


class SenderType(str, Enum):
    USER = "user"
    AI = "ai"
    SYSTEM = "system"


class MessageType(str, Enum):
    TEXT = "text"
    VOICE = "voice"
    JOB_CARD = "job_card"
    QUICK_REPLY = "quick_reply"
    ERROR = "error"


class PlanType(str, Enum):
    FREE = "free"
    PROFESSIONAL = "professional"
    BUSINESS = "business"


class PrioritySegment(str, Enum):
    SKILLED_BLUE_COLLAR = "skilled_blue_collar"
    STUDENT = "student"
    FREELANCER = "freelancer"
    DAILY_WAGE = "daily_wage"
    HOME_BASED_WOMAN = "home_based_woman"
    DOMESTIC_WORKER = "domestic_worker"
