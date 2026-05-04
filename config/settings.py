"""
config/settings.py
------------------
Central configuration loaded from environment variables / .env file.
"""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:password@localhost:5432/incident_db"
    SYNC_DATABASE_URL: str = "postgresql://postgres:password@localhost:5432/incident_db"

    # Temporal
    TEMPORAL_HOST: str = "localhost:7233"
    TEMPORAL_NAMESPACE: str = "default"
    TEMPORAL_TASK_QUEUE: str = "incident-task-queue"

    # Google AI  – use EITHER key:
    GEMINI_API_KEY: str = ""                        # Gemini REST API key
    GEMINI_MODEL: str = "gemini-2.0-flash"          # Available model for current API key
    GOOGLE_APPLICATION_CREDENTIALS: str = ""        # path to sweeti.json
    GCP_PROJECT_ID: str = ""
    GEMINI_FALLBACK_MODELS: str = "gemini-1.5-flash,gemini-1.5-pro"

    # Temporal retry tuning
    DEFAULT_ACTIVITY_MAX_ATTEMPTS: int = 3
    AI_ACTIVITY_MAX_ATTEMPTS: int = 4

    # App
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def use_service_account(self) -> bool:
        return bool(self.GOOGLE_APPLICATION_CREDENTIALS)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
