from fastapi import APIRouter

from app.dependencies import MemberRef, SessionDep
from app.services import documents
from app.views.documents import DocumentListView, DocumentView
from app.views.errors import error_responses

router = APIRouter(prefix="/v1/members/{ref}/documents", tags=["documents"])


@router.get("", response_model=DocumentListView, responses=error_responses(401, 403, 422, 503))
def list_documents(ref: MemberRef, session: SessionDep) -> DocumentListView:
    """200 with an empty list for a member without documents."""
    rows = documents.list_for_member(session, ref)
    return DocumentListView(documents=[DocumentView.model_validate(row) for row in rows])
