"""Typed settings for the standalone auth service."""

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore", frozen=True, populate_by_name=True
    )

    database_url: SecretStr | None = None
    auth_mode: Literal["cognito", "dev"] = "cognito"

    cognito_region: str = ""
    cognito_user_pool_id: str = ""
    cognito_client_id: str = ""
    cognito_jwks_url: str | None = None

    dev_auth_token: SecretStr | None = None

    cors_origins: str = "*"
    build: str = Field(
        default="dev", validation_alias=AliasChoices("BUILD", "COMMIT_ID")
    )
    log_level: str = "INFO"
    auto_create_schema: bool = False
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
            raise ValueError(
                "LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR or CRITICAL"
            )
        return level

    @model_validator(mode="after")
    def cognito_is_configured(self) -> "Settings":
        if self.auth_mode == "cognito" and (
            not self.cognito_region or not self.cognito_user_pool_id
        ):
            raise ValueError(
                "COGNITO_REGION and COGNITO_USER_POOL_ID are required in cognito mode"
            )
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip() for origin in self.cors_origins.split(",") if origin.strip()
        ]

    @property
    def cognito_issuer(self) -> str:
        return (
            f"https://cognito-idp.{self.cognito_region}.amazonaws.com/"
            f"{self.cognito_user_pool_id}"
        )

    @property
    def cognito_jwks(self) -> str:
        return self.cognito_jwks_url or f"{self.cognito_issuer}/.well-known/jwks.json"
