"""Typed settings, read once from environment variables when the app is created.

No .env file is loaded here: locally, pass it with `uv run --env-file ../.env`.
Secrets are SecretStr so that printing or logging the settings does not reveal them.
"""

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", frozen=True)

    database_url: SecretStr | None = None
    cors_origins: str = "*"
    # BUILD is set by the Dockerfile; COMMIT_ID is the fallback.
    build: str = Field(default="dev", validation_alias=AliasChoices("BUILD", "COMMIT_ID"))
    log_level: str = "INFO"
    enable_docs: bool = True
    # Voice turn (POST /v1/ai/chat). The route answers 503 until VOICE_DEMO_SECRET is set:
    # it signs the demo session tokens, so no unauthenticated call can reach the engine.
    voice_demo_secret: SecretStr | None = None
    # "hosted" also needs the gateway URL and key below; otherwise the engine stays offline.
    voice_model_mode: Literal["offline", "hosted"] = "offline"
    hackathon_ai_base_url: str | None = None
    hackathon_ai_key: SecretStr | None = None
    hackathon_ai_model: str = "claude-sonnet"

    @field_validator("build")
    @classmethod
    def short_sha(cls, value: str) -> str:
        return value[:7] or "dev"

    @field_validator("log_level")
    @classmethod
    def known_level(cls, value: str) -> str:
        level = value.upper() or "INFO"
        if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError("LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL")
        return level

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]
