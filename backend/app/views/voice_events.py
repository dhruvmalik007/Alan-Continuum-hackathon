"""Speech text is an input only. Responses carry routing metadata."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

Identifier = Annotated[
    str, StringConstraints(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
]


class VoiceEventRequestView(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal["patient-speech-event/1.0"]
    event_id: Identifier
    participant_ref: Annotated[str, StringConstraints(pattern=r"^mem_[0-9a-f]{8}$")]
    session_id: Identifier
    timestamp: AwareDatetime

    @field_validator("timestamp", mode="before")
    @classmethod
    def parse_timestamp(cls, value: object) -> object:
        return (
            datetime.fromisoformat(value.replace("Z", "+00:00"))
            if isinstance(value, str)
            else value
        )

    is_final: bool
    speaker: Annotated[str, StringConstraints(min_length=1, max_length=20)]
    source: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    text: Annotated[str, StringConstraints(max_length=1000)]
    transcription_quality: Annotated[float, Field(ge=0, le=1)] | None = None


class VoiceActionView(BaseModel):
    action_type: str
    recipient_role: str
    status: str


class VoiceEventResponseView(BaseModel):
    accepted: bool
    route: str | None = None
    reject_code: str | None = None
    duplicate: bool = False
    actions: list[VoiceActionView] = []
