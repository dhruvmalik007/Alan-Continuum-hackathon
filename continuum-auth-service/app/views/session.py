from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class UserView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    display_name: str
    member_ref: str | None
    created_at: datetime
    updated_at: datetime


class SessionRecordView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    created_at: datetime
    last_seen_at: datetime
    revoked_at: datetime | None


class StateView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    data: dict[str, Any]
    version: int
    updated_at: datetime


class SessionView(BaseModel):
    user: UserView
    session: SessionRecordView
    state: StateView


class MeView(BaseModel):
    user: UserView
    state_version: int


class SessionSyncRequest(BaseModel):
    member_ref: str | None = Field(default=None, pattern=r"^mem_[0-9a-f]{8}$")
    display_name: str | None = Field(default=None, max_length=200)


class HealthView(BaseModel):
    status: Literal["ok"] = "ok"
    build: str
    db: bool
    auth_mode: Literal["cognito", "dev"]
