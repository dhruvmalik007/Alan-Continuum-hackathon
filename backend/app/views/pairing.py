from pydantic import BaseModel, ConfigDict

from app.views.auth import MemberRefStr
from app.views.profile import Short


class PairingRequestView(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    member_ref: MemberRefStr
    display_name: Short | None = None


class PairingView(BaseModel):
    code: str
    deep_link: str | None
    paired: bool
    configured: bool
    detail: str
