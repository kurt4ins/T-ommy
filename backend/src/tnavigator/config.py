"""Application settings, read from environment variables prefixed with ``TNAV_``."""

from functools import cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_JWT_SECRET = "dev-insecure-secret-change-me"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TNAV_", env_file=".env", extra="ignore")

    environment: Literal["dev", "test", "prod"] = "dev"
    database_url: str = "postgresql+asyncpg://tnav:tnav@localhost:5432/tnavigator"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = Field(default=DEV_JWT_SECRET, min_length=16)
    access_token_ttl_hours: int = Field(default=24 * 14, gt=0)
    cookie_secure: bool = False
    cors_origins: list[str] = ["http://localhost:5173"]

    telegram_link_code_ttl_minutes: int = Field(default=15, gt=0)

    # Language model behind an OpenAI-compatible API. Without these the crawler does not extract anything.
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_timeout_seconds: float = Field(default=120, gt=0)

    # The crawler introduces itself with this name and pauses between requests to one site.
    crawler_user_agent: str = "TNavigatorBot/0.1 (educational project; reads public pages)"
    crawler_delay_seconds: float = Field(default=3, ge=0)
    crawler_timeout_seconds: float = Field(default=30, gt=0)

    @model_validator(mode="after")
    def _forbid_dev_secret_in_prod(self) -> "Settings":
        if self.environment == "prod" and self.jwt_secret == DEV_JWT_SECRET:
            raise ValueError("TNAV_JWT_SECRET must be set to a private value in prod")
        return self


@cache
def get_settings() -> Settings:
    return Settings()
