from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


def _no_nul(value: str) -> str:
    # PostgreSQL cannot store U+0000 in JSONB.
    if "\x00" in value:
        raise ValueError("NUL characters are not allowed")
    return value


Short = Annotated[str, StringConstraints(max_length=80), AfterValidator(_no_nul)]
Long = Annotated[str, StringConstraints(max_length=200), AfterValidator(_no_nul)]
ShortList = Annotated[list[Short], Field(max_length=20)]


class IntakeData(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    independence_status: Literal["independent", "not_independent"] | None
    entered_by_role: Literal["patient", "caregiver"]
    submitted_at: Annotated[str, StringConstraints(max_length=40)]
    evidence_ref: Annotated[
        str, StringConstraints(min_length=1, max_length=255), AfterValidator(_no_nul)
    ]

    @field_validator("submitted_at")
    @classmethod
    def valid_timestamp(cls, value: str) -> str:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("Timezone required")
        return value


class ConsentData(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    participation: bool
    notification_permission: bool


class ContactData(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    role: Literal["family_member", "caregiver"]
    full_name: Short
    relationship: Short
    phone_e164: Annotated[str, StringConstraints(pattern=r"^\+[1-9][0-9]{7,14}$", max_length=16)]
    uses_telegram: bool
    sharing_authorized: bool
    sharing_scope: Annotated[
        list[Literal["evening", "callback", "health", "urgent"]], Field(max_length=4)
    ] = []


class MedicationOrderData(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    frequency_type: Literal["scheduled", "as_needed"]
    times_per_day: Annotated[int, Field(ge=1, le=24)] | None = None
    quantity_value: Annotated[float | int, Field(gt=0, le=1000)]
    quantity_unit: Short
    local_times: Annotated[
        list[Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]],
        Field(max_length=24),
    ] = []

    @field_validator("local_times")
    @classmethod
    def unique_times(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError("Duplicate time")
        return value


class MedicationData(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    generic_name: Short
    strength_text: Short
    orders: Annotated[list[MedicationOrderData], Field(max_length=10)]


class ScreeningSummary(BaseModel):
    decision: Literal["PASS", "CANCEL"]
    reason_code: str
    policy_version: str


class ProfileData(BaseModel):
    """Same keys as the app's `profileToPayload`. Every one is optional."""

    # Strict: "1942" or true are not numbers. Unknown keys are refused, not dropped.
    model_config = ConfigDict(extra="forbid", strict=True)

    synthetic_demo: bool = False
    structured_medications: Annotated[list[MedicationData], Field(max_length=30)] | None = None

    @model_validator(mode="after")
    def synthetic_medications_only(self) -> "ProfileData":
        if self.structured_medications is not None and not self.synthetic_demo:
            raise ValueError("Structured medicines are synthetic demo data only")
        return self

    contacts: Annotated[list[ContactData], Field(max_length=2)] | None = None
    birth_date: Annotated[str, StringConstraints(max_length=10)] | None = None
    intake_case: IntakeData | None = None
    consent: ConsentData | None = None

    @field_validator("contacts")
    @classmethod
    def distinct_contacts(cls, value: list[ContactData] | None) -> list[ContactData] | None:
        if value is not None and (
            len({c.role for c in value}) != len(value)
            or len({c.phone_e164 for c in value}) != len(value)
        ):
            raise ValueError("Duplicate contact")
        return value

    @field_validator("birth_date")
    @classmethod
    def valid_birth_date(cls, value: str | None) -> str | None:
        if value is not None:
            born = date.fromisoformat(value)
            if born > datetime.now(UTC).date() or born.isoformat() != value:
                raise ValueError("Invalid birth date")
        return value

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
    screening_decision: ScreeningSummary | None = None
    data: ProfileData
    updated_at: datetime


class ProfileDeleted(BaseModel):
    deleted: bool = True
