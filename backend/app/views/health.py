from typing import Literal

from pydantic import BaseModel


class HealthView(BaseModel):
    status: Literal["ok"] = "ok"
    build: str
    db: bool


class LivenessView(BaseModel):
    status: Literal["ok"] = "ok"


class ReadinessView(BaseModel):
    status: Literal["ok", "unavailable"]
    db: bool
