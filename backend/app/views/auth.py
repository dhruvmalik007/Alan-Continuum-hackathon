from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

MEMBER_REF_PATTERN = r"^mem_[0-9a-f]{8}$"

MemberRefStr = Annotated[str, StringConstraints(pattern=MEMBER_REF_PATTERN)]


class DevTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref: MemberRefStr


class DevTokenView(BaseModel):
    token: str
    # S105 false positive: the name of the auth scheme, not a secret.
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105
    expires_in: int
