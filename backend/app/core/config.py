"""Typed settings, read once from environment variables when the app is created.

No .env file is loaded here: locally, pass it with `uv run --env-file ../.env`.
Secrets are SecretStr so that printing or logging the settings does not reveal them.
"""

import re
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # hide_input_in_errors: a startup error must not print a secret.
    # env_ignore_empty: a variable declared but left blank (`.env.example` placeholders, or a
    # Qovery variable not filled in yet) means "unset", not a value that fails validation.
    model_config = SettingsConfigDict(
        extra="ignore", frozen=True, hide_input_in_errors=True, env_ignore_empty=True
    )

    telegram_bot_username: str | None = Field(
        default=None, min_length=5, max_length=32, pattern=r"^[A-Za-z][A-Za-z0-9_]*[Bb][Oo][Tt]$"
    )
    # Fixed for a deployment, never taken from a request. The webhook answers 403 to every
    # call until TELEGRAM_WEBHOOK_SECRET is set (fail closed).
    telegram_webhook_secret: SecretStr | None = None
    telegram_bot_token: SecretStr | None = None
    # "dry_run" records that a reply would have been sent and sends nothing; "live" must be
    # chosen explicitly and needs the bot token.
    telegram_dispatch: Literal["dry_run", "live"] = "dry_run"
    internal_api_token: SecretStr | None = Field(default=None, min_length=32, max_length=256)
    database_url: SecretStr | None = None
    # Staging/demo only: create ORM tables on startup. Production uses migrations.
    auto_create_schema: bool = False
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
    # Speech worker (deploy/moshi: Kyutai speech-to-text and text-to-speech).
    # POST /v1/voice/turn answers 503 until this is set.
    voice_service_url: str | None = None
    # Demo only. The app's members have no screening file, so with dev auth on a signed-in
    # member speaks as this fictional participant (DEMO-001, ...). Unset: only the demo
    # session tokens open the voice routes.
    voice_demo_patient: str | None = None

    @model_validator(mode="after")
    def dev_auth_needs_a_secret(self) -> "Settings":
        if self.dev_auth_enabled and len(self.dev_auth_secret.get_secret_value()) < 32:
            raise ValueError("DEV_AUTH_SECRET needs 32 characters or more when dev auth is on")
        return self

    @model_validator(mode="after")
    def live_dispatch_needs_a_bot_token(self) -> "Settings":
        if self.telegram_dispatch == "live" and not self.telegram_bot_token:
            raise ValueError("TELEGRAM_BOT_TOKEN is needed when TELEGRAM_DISPATCH is live")
        return self

    @field_validator("voice_service_url")
    @classmethod
    def plain_http_url(cls, value: str | None) -> str | None:
        value = (value or "").strip().rstrip("/")
        if not value:
            return None
        parts = urlsplit(value)
        plain = not (parts.username or parts.password or parts.query or parts.fragment)
        if parts.scheme not in {"http", "https"} or not parts.hostname or not plain:
            raise ValueError("VOICE_SERVICE_URL must be a plain http(s) URL")
        return value

    @field_validator("voice_demo_patient")
    @classmethod
    def demo_participant_id(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        if not value:
            return None
        if not re.fullmatch(r"DEMO-\d{3}", value):
            raise ValueError("VOICE_DEMO_PATIENT must be a demo participant id such as DEMO-001")
        return value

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
