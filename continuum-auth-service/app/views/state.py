from typing import Any

from pydantic import BaseModel, Field


class StateUpdate(BaseModel):
    data: dict[str, Any]
    version: int = Field(ge=1)
