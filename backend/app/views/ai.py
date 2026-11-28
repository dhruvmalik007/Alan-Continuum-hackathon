from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ActionStatus = Literal[
    "simulated",  # dry run: recorded, nothing sent
    "provider_accepted",  # the provider took the message; not read, nobody is calling yet
    "queued",  # the send failed and will be retried
    "failed",  # the send failed and will not be retried
    "delivery_unknown",  # the provider may or may not have taken it; not retried
    "not_authorized",  # suppressed: consent, opt-in or the private chat is missing
    "cancelled",
]


class ChatRequestView(BaseModel):
    """One utterance. The patient is the bearer token, never a field of this body."""

    message: str = Field(min_length=1, max_length=1000)
    # Kept for existing callers. The server decides the model and its output limit.
    max_tokens: int = Field(default=1024, ge=1, le=1024)
    utterance_id: str | None = Field(
        default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$"
    )
    timestamp: datetime | None = None
    language: Literal["en", "fr"] | None = None
    is_final: bool = True
    transcription_quality: float | None = Field(default=None, ge=0, le=1)
    speaker: Literal["patient", "assistant", "other"] = "patient"
    source: Literal["patient_microphone_stt", "assistant_tts", "conversation_playback"] = (
        "patient_microphone_stt"
    )


class ActionView(BaseModel):
    action: str
    recipient_role: Literal["family_member", "caregiver"]
    recipient: str
    status: ActionStatus


class ConversationView(BaseModel):
    state: Literal["idle", "awaiting_clarification"]
    clarification_pending: bool
    clarification_kind: Literal["recipient", "confirm"] | None


class SpeechView(BaseModel):
    """How the reply may be rendered. `verbatim`: show or speak the text exactly as given."""

    renderer: Literal["text_only"]
    verbatim: bool


class ChatReplyView(BaseModel):
    # `reply` and `model` are the fields existing callers read.
    reply: str
    model: str
    accepted: bool
    utterance_id: str
    language: Literal["en", "fr"]
    route: str
    reply_source: Literal["fixed_rule", "template", "model"]
    conversation: ConversationView
    actions: list[ActionView]
    duplicate: bool
    speech: SpeechView


class AiHealthView(BaseModel):
    configured: bool
    model: str
    turn_engine: bool
    model_mode: Literal["offline", "hosted"]
    dispatch: Literal["dry_run"]
