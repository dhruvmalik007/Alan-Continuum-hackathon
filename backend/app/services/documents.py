from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document


def list_for_member(session: Session, member_ref: str) -> Sequence[Document]:
    """Newest first."""
    query = (
        select(Document)
        .where(Document.member_ref == member_ref)
        .order_by(Document.created_at.desc(), Document.doc_id.desc())
    )
    return session.scalars(query).all()
