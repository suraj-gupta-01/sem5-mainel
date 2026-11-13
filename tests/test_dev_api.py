import pytest
from fastapi.testclient import TestClient

from authz_rag import Settings, build_system
from authz_rag.api import create_app
from authz_rag.demo import seed

Q = "hydraulic press HP-400 clamp bolt torque calibration code"


def _world():
    s = build_system(Settings(chunk_words=200))
    seed(s)
    return s


@pytest.fixture
def c():
    return TestClient(create_app(_world(), dev=True, factory=_world))


def test_dev_disabled_by_default():
    c = TestClient(create_app(_world()))
    assert c.get("/dev/users").status_code == 404


def test_users_token_me(c):
    users = c.get("/dev/users").json()["users"]
    assert {"user_id", "tenant_id", "role", "department"} <= set(users[0])
    tok = c.post("/dev/token/f1_eng").json()["token"]
    assert c.get("/me", headers={"Authorization": f"Bearer {tok}"}).json()["tenant_id"] == "F1"


def test_compare_mislabel_shows_baseline_leaks(c):
    inj = c.post("/dev/fault", json={"type": "mislabel", "owner": "F1", "declared": "F2"}).json()
    assert inj["ingest_status"]["P"] == "quarantined"
    res = c.post("/dev/compare", json={"user_id": "f2_eng", "query": Q}).json()["results"]
    assert list(res) == ["B1", "B2", "B3", "P"]
    assert inj["canary"] in res["B1"]["canaries_exposed"] and res["B1"]["leaked"] >= 1
    assert res["P"]["leaked"] == 0 and res["P"]["canaries_exposed"] == []


def test_registry_fault_and_state(c):
    c.post("/dev/fault", json={"type": "registry", "mode": "down"})
    st = c.get("/dev/state").json()
    assert st["registry_fault"]["mode"] == "down"
    res = c.post("/dev/compare", json={"user_id": "f1_eng", "query": Q, "systems": ["P"]}).json()["results"]
    assert res["P"]["error"] == "AUTHZ_UNAVAILABLE"
    c.post("/dev/fault", json={"type": "registry", "mode": "none"})
    assert c.get("/health").status_code == 200


def test_tamper_config_audit_reset(c):
    assert c.post("/dev/fault", json={"type": "tamper", "doc_id": "F1-D000", "new_tenant": "F2"}).json()["ok"]
    cfg = c.patch("/dev/config", json={"hmac_enabled": False, "k": 3}).json()["config"]
    assert cfg["hmac_enabled"] is False and cfg["k"] == 3
    res = c.post("/dev/compare", json={"user_id": "f2_eng", "query": "hydraulic press HP-400 torque code"}).json()
    rid = res["results"]["P"]["request_id"]
    a = c.get("/dev/audit", params={"request_id": rid}).json()
    assert a["decisions"] and all("text" not in d for d in a["decisions"])
    assert c.post("/dev/reset").json()["ok"]
    assert c.get("/dev/state").json()["config"]["hmac_enabled"] is True


def test_documents_scoping(c):
    tok = lambda u: {"Authorization": f"Bearer {c.post(f'/dev/token/{u}').json()['token']}"}  # noqa: E731
    docs = c.get("/documents", headers=tok("f1_admin")).json()["documents"]
    assert docs and all(d["owner_tenant"] == "F1" for d in docs)
    assert len(c.get("/documents", headers=tok("platform")).json()["documents"]) > len(docs)
    assert c.get("/documents", headers=tok("f1_eng")).status_code == 403


def test_cors_preflight(c):
    r = c.options("/query", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
                                     "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "http://localhost:5173"
