"""Contract 6.4: the list of extracted documents. Upload comes with BE-04."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.document import Document

REF = "mem_7e039585"
OTHER = "mem_00000001"
URL = f"/v1/members/{REF}/documents"
NOW = datetime(2026, 11, 28, 9, 30, tzinfo=UTC)


def document(doc_id: str, member_ref: str = REF, age_minutes: int = 0, **fields) -> Document:
    values = {
        "filename": "ordonnance.pdf",
        "mime": "application/pdf",
        "kind": "ordonnance",
        "pages": 1,
        "chars": 812,
        "scanned": False,
        "labels": ["Kardégic"],
        "preview": "Ordonnance du 20 novembre",
        "extracted": {"conditions": ["zz-extracted-text"]},
        "created_at": NOW - timedelta(minutes=age_minutes),
    }
    return Document(doc_id=doc_id, member_ref=member_ref, **(values | fields))


def store(engine, *documents: Document) -> None:
    with Session(engine) as session:
        session.add_all(documents)
        session.commit()


def test_a_new_member_has_an_empty_list(api, as_member):
    r = api.get(URL, headers=as_member(REF))
    assert (r.status_code, r.json()) == (200, {"documents": []})


def test_documents_are_the_members_own_newest_first(api, as_member, db_engine):
    store(
        db_engine,
        document("doc_old", age_minutes=10),
        document("doc_new"),
        document("doc_other", member_ref=OTHER),
    )
    r = api.get(URL, headers=as_member(REF))
    assert [d["doc_id"] for d in r.json()["documents"]] == ["doc_new", "doc_old"]


def test_a_document_view_never_carries_the_extracted_text(api, as_member, db_engine):
    store(db_engine, document("doc_a", preview="x" * 500))
    r = api.get(URL, headers=as_member(REF))
    assert r.json()["documents"][0] == {
        "doc_id": "doc_a",
        "filename": "ordonnance.pdf",
        "kind": "ordonnance",
        "pages": 1,
        "chars": 812,
        "scanned": False,
        "labels": ["Kardégic"],
        "preview": "x" * 180,
    }
    assert "zz-extracted-text" not in r.text


def test_documents_are_protected(api, as_member):
    assert api.get(URL).status_code == 401
    assert api.get(URL, headers=as_member(OTHER)).status_code == 403
