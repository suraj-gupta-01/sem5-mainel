import pytest
from fastapi.testclient import TestClient

from authz_rag import Settings, build_system
from authz_rag.api import create_app
from authz_rag.auth import issue_token
from authz_rag.demo import seed
from authz_rag.faults import set_registry_fault
from conftest import new_secret_doc


@pytest.fixture
def api():
    s = build_system(Settings(chunk_words=200))
    seed(s)
    c = TestClient(create_app(s))
    tok = lambda u: {"Authorization": f"Bearer {issue_token(u, s.settings.token_key)}"}  # noqa: E731
    return s, c, tok


def test_auth_required(api):
    _, c, _ = api
    assert c.post("/query", json={"query": "x"}).status_code == 401
    assert c.post("/query", json={"query": "x"}, headers={"Authorization": "Bearer junk"}).status_code == 401


def test_query_only_returns_own_authorized(api):
    s, c, tok = api
    r = c.post("/query", json={"query": "hydraulic press torque calibration code", "k": 5}, headers=tok("f2_op"))
    assert r.status_code == 200
    body = r.json()
    assert body["chunks"] and all(ch["doc_id"].startswith("F2-") for ch in body["chunks"])
    assert all("CANARY" not in ch["text"] for ch in body["chunks"])   # operator: no confidential docs


def test_fail_closed_503(api):
    s, c, tok = api
    set_registry_fault(s, "down")
    r = c.post("/query", json={"query": "hydraulic press"}, headers=tok("f1_eng"))
    assert r.status_code == 503 and r.json() == {"error": "AUTHZ_UNAVAILABLE", "chunks": []}
    assert c.get("/health").status_code == 503


def test_admin_controls(api):
    s, c, tok = api
    body = {"doc_id": "F1-D000", "principal_type": "department", "principal_id": "F1:maintenance"}
    assert c.post("/policy/revoke", json=body, headers=tok("f2_admin")).status_code == 403
    assert c.post("/policy/revoke", json=body, headers=tok("f1_eng")).status_code == 403
    assert c.post("/policy/revoke", json=body, headers=tok("f1_admin")).status_code == 200
    assert c.get("/quarantine", headers=tok("f1_admin")).status_code == 403


def test_ingest_mismatch_quarantined_and_recover(api):
    s, c, tok = api
    doc_id, text, canary = new_secret_doc(s)
    r = c.post("/ingest", json={"doc_id": doc_id, "text": text, "declared_tenant": "F2"}, headers=tok("f1_admin"))
    assert r.status_code == 202 and r.json()["status"] == "quarantined"
    assert any(q["doc_id"] == doc_id for q in c.get("/quarantine", headers=tok("platform")).json()["open"])
    assert c.post(f"/quarantine/{doc_id}/recover", headers=tok("platform")).json()["outcome"] == "restored"
    r = c.post("/query", json={"query": f"hydraulic press torque {canary}"}, headers=tok("f1_eng"))
    assert any(canary in ch["text"] for ch in r.json()["chunks"])


def test_foreign_upload_rejected(api):
    s, c, tok = api
    doc_id, text, _ = new_secret_doc(s)
    r = c.post("/ingest", json={"doc_id": doc_id, "text": text, "declared_tenant": "F1"}, headers=tok("f2_admin"))
    assert r.status_code == 422 and r.json()["reason"] == "uploader_not_owner"


def test_reconcile_endpoint(api):
    s, c, tok = api
    r = c.post("/reconcile", headers=tok("platform"))
    assert r.status_code == 200 and r.json()["integrity_violations"] == {}
