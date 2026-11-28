from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.models.types import JsonColumn


class Document(Base):
    """What was extracted from an uploaded document. The raw file is never stored."""

    __tablename__ = "documents"

    doc_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    # No foreign key: a document may be uploaded before the profile creates the member.
    member_ref: Mapped[str] = mapped_column(String(12))
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20))
    pages: Mapped[int] = mapped_column(Integer)
    chars: Mapped[int] = mapped_column(Integer)
    scanned: Mapped[bool]
    labels: Mapped[list[str]] = mapped_column(JsonColumn)
    preview: Mapped[str] = mapped_column(String(180))
    extracted: Mapped[dict[str, Any]] = mapped_column(JsonColumn)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_documents_member_ref_created_at", member_ref, text("created_at DESC")),
    )
