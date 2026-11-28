from typing import Literal

from pydantic import BaseModel, ConfigDict, field_validator

PREVIEW_MAX_CHARS = 180


class DocumentView(BaseModel):
    """DocView: metadata only. The extracted content has no field here."""

    model_config = ConfigDict(from_attributes=True)

    doc_id: str
    filename: str
    kind: Literal["ordonnance", "compte_rendu", "sortie", "analyse", "autre"]
    pages: int
    chars: int
    scanned: bool
    labels: list[str]
    preview: str

    @field_validator("preview", mode="before")
    @classmethod
    def cap(cls, value: str) -> str:
        return value[:PREVIEW_MAX_CHARS]


class DocumentListView(BaseModel):
    documents: list[DocumentView]
