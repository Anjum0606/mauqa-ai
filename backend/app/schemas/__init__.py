"""Pydantic request/response schemas, one module per resource."""

from app.schemas.application import (
    ApplicationAIScore,
    ApplicationCreate,
    ApplicationRead,
    ApplicationStatusUpdate,
    ApplicationWithJob,
    ApplicationWithWorker,
)
from app.schemas.chat import (
    ChatMessageCreate,
    ChatMessageRead,
    ChatSendResponse,
    ChatSessionCreate,
    ChatSessionRead,
    JobCardOut,
)
from app.schemas.job import (
    JobCreate,
    JobListItem,
    JobRead,
    JobUpdate,
    NearbyJob,
    RecommendedJob,
)
from app.schemas.payment import TransactionCreate, TransactionRead
from app.schemas.subscription import SubscriptionRead
from app.schemas.user import (
    SkillAdd,
    SkillIn,
    SkillRemove,
    UserCreate,
    UserRead,
    UserStats,
    UserUpdate,
)

__all__ = [
    "ApplicationAIScore",
    "ApplicationCreate",
    "ApplicationRead",
    "ApplicationStatusUpdate",
    "ApplicationWithJob",
    "ApplicationWithWorker",
    "ChatMessageCreate",
    "ChatMessageRead",
    "ChatSendResponse",
    "ChatSessionCreate",
    "ChatSessionRead",
    "JobCardOut",
    "JobCreate",
    "JobListItem",
    "JobRead",
    "JobUpdate",
    "NearbyJob",
    "RecommendedJob",
    "SkillAdd",
    "SkillIn",
    "SkillRemove",
    "SubscriptionRead",
    "TransactionCreate",
    "TransactionRead",
    "UserCreate",
    "UserRead",
    "UserStats",
    "UserUpdate",
]
