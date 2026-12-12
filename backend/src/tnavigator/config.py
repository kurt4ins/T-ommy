"""Application settings, read from environment variables prefixed with ``TNAV_``."""

from functools import cache
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator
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
    # Without a token the bot process idles and nothing is sent; everything else keeps working.
    telegram_bot_token: str | None = None
    telegram_bot_username: str | None = None

    # Address the service is reachable at from outside; the calendar subscription link is built from it.
    public_base_url: str = "http://localhost:8000"

    # People have no time zone of their own in the profile: reminders go out by this one for everybody.
    notifications_timezone: str = "Europe/Moscow"
    reminder_hour: int = Field(default=10, ge=0, le=23)
    # Full days after a deadline before an unmarked step is reported as missed.
    deadline_missed_grace_days: int = Field(default=1, ge=0)

    @field_validator("database_url", mode="before")
    @classmethod
    def _async_database_url(cls, value: object) -> object:
        if isinstance(value, str):
            if value.startswith("postgresql://"):
                return "postgresql+asyncpg://" + value.removeprefix("postgresql://")
            if value.startswith("postgres://"):
                return "postgresql+asyncpg://" + value.removeprefix("postgres://")
        return value

    # Product analytics (PostHog). Without the key nothing is sent; see docs/analytics.md.
    posthog_api_key: str | None = None
    # EU cloud by default; a self-hosted PostHog works the same way.
    posthog_host: str = "https://eu.i.posthog.com"

    @field_validator("telegram_bot_token", "telegram_bot_username", "posthog_api_key", mode="before")
    @classmethod
    def _empty_means_unset(cls, value: object) -> object:
        # Compose passes unset variables as empty strings.
        return value or None

    @field_validator("notifications_timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        ZoneInfo(value)
        return value

    # Language model behind an OpenAI-compatible API. Without these the crawler does not extract anything.
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    llm_timeout_seconds: float = Field(default=120, gt=0)

    # The ceiling of one agent run. When it is hit, the run ends as "limit exceeded" and gives out nothing.
    agent_max_model_calls: int = Field(default=40, gt=0)
    agent_max_tokens: int = Field(default=200_000, gt=0)
    agent_max_seconds: float = Field(default=180, gt=0)
    # Model calls inside one stage before the stage is closed.
    agent_stage_max_steps: int = Field(default=6, gt=0)
    # How many times a route that did not pass the check may be fixed before the run refuses.
    agent_repair_attempts: int = Field(default=1, ge=0)
    # Runs a person may start in 24 hours: builds, chat messages and goal suggestions together.
    agent_runs_per_day: int = Field(default=40, gt=0)
    # Reactions in the feed before goals are suggested.
    agent_suggest_min_reactions: int = Field(default=5, gt=0)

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
