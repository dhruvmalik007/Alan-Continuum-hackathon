from datetime import datetime

from pydantic import BaseModel


# What every service except the dispatcher may know about a bound chat. There is deliberately
# no Telegram identifier field here; a test walks every view and fails if one appears.
class ChatBindingView(BaseModel):
    binding_id: str
    contact_id: str
    chat_ref: str
    verified: bool
    verified_at: datetime | None
    revoked_at: datetime | None


class TelegramAckView(BaseModel):
    """What Telegram expects back. The incoming update is parsed by the service, never echoed."""

    ok: bool
