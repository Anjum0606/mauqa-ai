"""
Application settings.

Every configurable value lives here and is loaded from environment variables
(or a local .env file). Nothing else in the codebase should call os.getenv()
directly — that way a missing variable fails loudly at startup instead of
producing a None deep inside a request handler.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- App ---
    APP_NAME: str = "Mauqa.ai"
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"
    DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"
    SECRET_KEY: str = Field(min_length=16)

    # --- PostgreSQL ---
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "mauqa"
    POSTGRES_PASSWORD: str = "mauqa"
    POSTGRES_DB: str = "mauqa"

    # --- Redis ---
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0

    # --- MongoDB (chat / AI logs) ---
    MONGO_URI: str = "mongodb://localhost:27017"
    MONGO_DB: str = "mauqa_logs"

    # --- AI ---
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o"
    OPENAI_MAX_TOKENS: int = 800
    CHAT_CONTEXT_MESSAGES: int = 20      # how many past messages we resend

    # --- Google Cloud (STT / TTS) ---
    GOOGLE_APPLICATION_CREDENTIALS: str = ""
    GOOGLE_CLOUD_PROJECT_ID: str = ""   # required by the Speech-to-Text v2 recognizer path
    STT_LANGUAGE_CODE: str = "ur-PK"
    STT_MODEL: str = "chirp_2"          # verify against current GCP docs before going live
    TTS_VOICE_NAME: str = "ur-PK-Standard-A"

    # --- Firebase ---
    FIREBASE_CREDENTIALS_PATH: str = ""

    # --- WhatsApp (Cloud API) ---
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_VERIFY_TOKEN: str = ""
    WHATSAPP_APP_SECRET: str = ""   # HMAC key for X-Hub-Signature-256 verification

    # --- Payments ---
    JAZZCASH_MERCHANT_ID: str = ""
    JAZZCASH_PASSWORD: str = ""
    JAZZCASH_INTEGRITY_SALT: str = ""
    JAZZCASH_SANDBOX: bool = True
    EASYPAISA_STORE_ID: str = ""
    EASYPAISA_HASH_KEY: str = ""

    # --- Business rules ---
    COMMISSION_PERCENT_DEFAULT: float = 7.0
    COMMISSION_PERCENT_GIG: float = 10.0
    COMMISSION_PERCENT_FULL_TIME: float = 5.0
    MIN_MATCH_SCORE: float = 60.0        # below this we don't show the job
    JOB_SEARCH_RADIUS_KM_DEFAULT: int = 15

    # --- Rate limits ---
    OTP_RATE_LIMIT_PER_HOUR: int = 5
    CHAT_RATE_LIMIT_PER_MINUTE: int = 20

    # --- Observability ---
    SENTRY_DSN: str = ""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def DATABASE_URL(self) -> str:
        """Async URL used by the app at runtime."""
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def SYNC_DATABASE_URL(self) -> str:
        """Sync URL used by Alembic migrations (Alembic can't use asyncpg cleanly)."""
        return (
            f"postgresql+psycopg2://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def REDIS_URL(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"


@lru_cache
def get_settings() -> Settings:
    """Cached so the .env file is parsed exactly once per process."""
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
