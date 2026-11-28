"""Typed settings, read once from environment variables when the app is created.

No .env file is loaded here: locally, pass it with `uv run --env-file ../.env`.
Secrets are SecretStr so that printing or logging the settings does not reveal them.
"""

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
