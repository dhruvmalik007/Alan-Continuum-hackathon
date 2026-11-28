"""Typed settings, read once from environment variables when the app is created.

No .env file is loaded here: locally, pass it with `uv run --env-file ../.env`.
Secrets are SecretStr so that printing or logging the settings does not reveal them.
"""

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # hide_input_in_errors: a startup error must not print a secret.
    model_config = SettingsConfigDict(extra="ignore", frozen=True, hide_input_in_errors=True)

    telegram_bot_username: str | None = Field(
        default=None, min_length=5, max_length=32, pattern=r"^[A-Za-z][A-Za-z0-9_]*[Bb][Oo][Tt]$"
    )
    internal_api_token: SecretStr | None = Field(default=None, min_length=32, max_length=256)
    database_url: SecretStr | None = None
    cors_origins: str = "*"
    # BUILD is set by the Dockerfile; COMMIT_ID is the fallback.
    build: str = Field(default="dev", validation_alias=AliasChoices("BUILD", "COMMIT_ID"))
    log_level: str = "INFO"
    enable_docs: bool = True
    # Off by default: the dev route gives a token to anyone who knows a member ref.
    dev_auth_enabled: bool = False
    dev_auth_secret: SecretStr = SecretStr("")
    # Voice turn (POST /v1/ai/chat). The route answers 503 until VOICE_DEMO_SECRET is set:
    # it signs the demo session tokens, so no unauthenticated call can reach the engine.
    voice_demo_secret: SecretStr | None = None
    # "hosted" also needs the gateway URL and key below; otherwise the engine stays offline.
    voice_model_mode: Literal["offline", "hosted"] = "offline"
    hackathon_ai_base_url: str | None = None
    hackathon_ai_key: SecretStr | None = None
    hackathon_ai_model: str = "claude-sonnet"

    @model_validator(mode="after")
    def dev_auth_needs_a_secret(self) -> "Settings":
        if self.dev_auth_enabled and len(self.dev_auth_secret.get_secret_value()) < 32:
            raise ValueError("DEV_AUTH_SECRET needs 32 characters or more when dev auth is on")
        return self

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
