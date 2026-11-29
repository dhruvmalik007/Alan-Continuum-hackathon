"""The exact reference-only voice-handoff/1.0 response."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[str, StringConstraints(min_length=1, max_length=255)]
Clock = Annotated[str, StringConstraints(pattern=r"^\d{2}:\d{2}$")]


class StrictView(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CheckinView(StrictView):
    methods: Annotated[list[Text], Field(min_length=1, max_length=10)]
    checkin_time_local: Clock
    update_time_local: Clock
    reply_options: Annotated[list[Text], Field(max_length=10)]
    accessibility: Annotated[list[Text], Field(max_length=20)]
    paused: bool


class EmergencyView(StrictView):
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    numbers: Annotated[list[Text], Field(min_length=1, max_length=10)]


class HandoffView(StrictView):
    schema_version: Literal["voice-handoff/1.0"]
    participant_ref: Annotated[str, StringConstraints(pattern=r"^mem_[0-9a-f]{8}$")]
    language: Annotated[str, StringConstraints(pattern=r"^[a-z]{2}$")]
    time_zone: Annotated[str, StringConstraints(min_length=3, max_length=64)]
    checkin: CheckinView
    medication_plan_ref: Annotated[str, StringConstraints(pattern=r"^medplan_[0-9a-f]{12}$")]
    contact_plan_ref: Annotated[str, StringConstraints(pattern=r"^contactplan_[0-9a-f]{12}$")]
    emergency: EmergencyView
    voice_model: Literal["kyutai/moshiko-pytorch-bf16"]
    policy_version: Text
