from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.db import get_db
from app.core.meta import require_ready
from app.modules.trust_by_design import router as router_mod
from app.modules.trust_by_design.ingest import CHUNKS, DOCUMENTS
from app.modules.trust_by_design.tests.fakes import FakeDb, FakeProvider

URL = "/api/trust-by-design"
POLICY = b"""ACME HOLDINGS
Agent Policy
Document ID: ACME-POL-9
1. Stopping
1.1 Stop capability. Every agent must be stoppable within one minute by a named person.
"""


@pytest.fixture
def db() -> FakeDb:
    db = FakeDb()
    db[DOCUMENTS].docs = [{"_id": "BF-POL-IT-007", "org_id": "BF", "source": "seed"}]
    return db


@pytest.fixture
def api(db: FakeDb, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    from app.main import create_app

    monkeypatch.setattr(router_mod, "make_provider", lambda settings: FakeProvider())

    async def searchable(*args, **kwargs) -> bool:
        return True

    monkeypatch.setattr(router_mod, "wait_until_searchable", searchable)
    app = create_app()
    app.dependency_overrides[require_ready] = lambda: None
    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app) as c:
        yield c


def test_upload_parses_embeds_and_stores_chunks(api: TestClient, db: FakeDb):
    r = api.post(f"{URL}/documents", files={"file": ("acme.txt", POLICY, "text/plain")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["doc_id"], body["org_id"], body["org_name"]) == (
        "ACME-POL-9",
        "ACME",
        "Acme Holdings",
    )
    assert body["source"] == "upload"
    chunks = db[CHUNKS].docs
    assert body["chunk_count"] == len(chunks) == 2
    assert chunks[1]["section_path"] == "1 Stopping › 1.1 Stop capability"
    assert all(len(c["embedding"]) == 2 for c in chunks)

    again = api.post(f"{URL}/documents", files={"file": ("acme.txt", POLICY, "text/plain")})
    assert again.status_code == 200
    assert len(db[CHUNKS].docs) == 2


def test_upload_for_a_new_named_organization(api: TestClient):
    r = api.post(
        f"{URL}/documents",
        files={"file": ("notes.md", b"# Logging\nAll agent actions are logged.", "text/markdown")},
        data={"org_name": "Northwind Traders"},
    )
    assert r.status_code == 200, r.text
    assert (r.json()["org_id"], r.json()["doc_id"]) == ("NORTHWIND-TRADERS", "notes")


@pytest.mark.parametrize(
    ("name", "data", "status", "code"),
    [
        ("virus.exe", b"MZ", 400, "UNSUPPORTED_FILE"),
        ("big.txt", b"a" * (router_mod.MAX_UPLOAD_BYTES + 1), 413, "FILE_TOO_LARGE"),
        ("anon.txt", b"Agents must log actions.", 400, "ORG_REQUIRED"),
    ],
)
def test_upload_rejections(api: TestClient, name: str, data: bytes, status: int, code: str):
    r = api.post(f"{URL}/documents", files={"file": (name, data, "application/octet-stream")})
    assert r.status_code == status
    assert r.json()["error"]["code"] == code


def test_seeded_documents_cannot_be_deleted(api: TestClient, db: FakeDb):
    r = api.delete(f"{URL}/documents/BF-POL-IT-007")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "SEED_DOC_READONLY"
    assert len(db[DOCUMENTS].docs) == 1


def test_uploaded_documents_can_be_deleted(api: TestClient, db: FakeDb):
    api.post(f"{URL}/documents", files={"file": ("acme.txt", POLICY, "text/plain")})
    assert api.delete(f"{URL}/documents/ACME-POL-9").status_code == 204
    assert db[CHUNKS].docs == []
    assert [d["_id"] for d in db[DOCUMENTS].docs] == ["BF-POL-IT-007"]


def test_assessment_for_unknown_org_is_rejected(api: TestClient):
    r = api.post(f"{URL}/assessments", json={"org_id": "NOPE"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "ORG_NOT_FOUND"


def test_evidence_for_unknown_requirement_is_rejected(api: TestClient):
    r = api.post(f"{URL}/evidence", json={"org_id": "BF", "req_id": "MP-999-R1"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "REQUIREMENT_NOT_FOUND"
