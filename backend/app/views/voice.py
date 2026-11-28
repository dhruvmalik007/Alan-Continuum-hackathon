from typing import Literal

from pydantic import BaseModel

from app.views.ai import ChatReplyView


class SpokenReplyView(BaseModel):
    """The reply as audio, ready to play: `data:audio/wav;base64,<base64>`."""

    media_type: Literal["audio/wav"]
    base64: str


class VoiceTurnView(BaseModel):
    # What the patient was heard to say. Empty when nothing was heard.
    heard: str
    # The same object POST /v1/ai/chat returns for these words.
    turn: ChatReplyView
    # None when the speech worker could not speak: the app then speaks `turn.reply` itself.
    audio: SpokenReplyView | None
