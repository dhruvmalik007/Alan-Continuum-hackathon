from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)


def _no_nul(value: str) -> str:
    # PostgreSQL cannot store U+0000 in JSONB.
    if "\x00" in value:
        raise ValueError("NUL characters are not allowed")
    return value


Short = Annotated[str, StringConstraints(max_length=80), AfterValidator(_no_nul)]
Long = Annotated[str, StringConstraints(max_length=200), AfterValidator(_no_nul)]
ShortList = Annotated[list[Short], Field(max_length=20)]


class ProfileData(BaseModel):
    """Same keys as the app's `profileToPayload`. Every one is optional."""

    # Strict: "1942" or true are not numbers. Unknown keys are refused, not dropped.
    model_config = ConfigDict(extra="forbid", strict=True)

    display_name: Short | None = None
    birth_year: Annotated[int, Field(ge=1900)] | None = None
    weight_kg: Annotated[int | float, Field(ge=20, le=300)] | None = None
    surgery: Long | None = None
    surgery_date: Short | None = None
    mobility: Literal["seul", "aide", "fauteuil"] | None = None
    lives_with: Literal["seul", "famille", "ehpad"] | None = None
    conditions: ShortList | None = None
    medications: ShortList | None = None
    gp_name: Short | None = None

    @field_validator("birth_year")
    @classmethod
    def not_in_the_future(cls, value: int | None) -> int | None:
        if value is not None and value > datetime.now(UTC).year:
            raise ValueError("birth_year is in the future")
        return value


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: ProfileData


class ProfileView(BaseModel):
    data: ProfileData
    updated_at: datetime


class ProfileDeleted(BaseModel):
    deleted: bool = True
