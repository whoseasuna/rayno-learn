"""Application configuration loaded from environment variables."""
from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Core
    app_name: str = "Rayno Learn"
    environment: str = "development"
    secret_key: str = "dev-secret-change-me"
    database_url: str = "sqlite:///./rayno.db"
    log_level: str = "INFO"
    cors_origins: str = "*"

    # Auth
    jwt_ttl_hours: int = 72
    allow_dev_login: bool = False
    admin_email: str = "admin@rayno.local"
    admin_password: str = ""
    admin_name: str = "Super Admin"

    # Telegram
    telegram_bot_token: str = ""
    telegram_bot_username: str = ""
    telegram_admin_ids: str = ""
    telegram_storage_channel_id: str = ""
    telegram_webhook_secret: str = ""
    miniapp_url: str = ""
    public_base_url: str = ""

    # AI (provider independent; optional)
    ai_provider: str = "none"  # none | openai | gemini
    ai_api_key: str = ""
    ai_base_url: str = ""
    ai_model: str = ""
    ai_timeout_seconds: int = 60

    # Content automation
    auto_ingest_enabled: bool = True
    auto_ingest_target: int = 1200

    # Learning defaults
    free_daily_questions: int = 30
    default_daily_goal: int = 30
    leaderboard_min_attempts: int = 1
    difficulty_min_sample: int = 5

    @property
    def admin_ids(self) -> List[int]:
        return [int(part) for part in self.telegram_admin_ids.replace(";", ",").split(",") if part.strip().isdigit()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @property
    def sqlalchemy_url(self) -> str:
        url = self.database_url.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        return url

    @property
    def allowed_origins(self) -> List[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
