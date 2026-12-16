"""Phase 0 (PRD "Harden the core"): one regression test per known defect, plus L6.2 / L6.3."""
import pytest
from fastapi.testclient import TestClient

from authz_rag import Settings, build_system
from authz_rag.api import create_app
from authz_rag.auth import issue_token
from authz_rag.consistency import EpochTracker
from authz_rag.demo import seed
from authz_rag.engine import decide
from authz_rag.models import AclEntry, Hint, PolicyRecord, Reason, Subject
from authz_rag.signing import Signer, Verifier
from conftest import U, leaks, new_secret_doc


@pytest.fixture
def api():
    s = build_system(Settings(chunk_words=200))
    seed(s)
    c = TestClient(create_app(s))
    tok = lambda u: {"Authorization": f"Bearer {issue_token(u, s.settings.token_key)}"}  # noqa: E731
    return s, c, tok


# ---- Defect 1 / L2.8: re-ingesting a shorter document must not quarantine it
def test_d1_reingest_shorter_doc_replaces_old_points():
    s = build_system(Settings(chunk_words=10, chunk_overlap=2))
    seed(s)
    doc_id, text, canary = new_secret_doc(s)
    long_text = text + " " + " ".join(f"step{i} check guard" for i in range(40))
    assert s.ingestor.ingest(doc_id, long_text, "F1").chunks > 3
    assert s.ingestor.ingest(doc_id, text, "F1").status == "indexed"
    r = s.gateway.query(U["f1_eng"], "hydraulic press clamp bolt torque calibration code", k=10)
    assert r.chunks, f"owner lost access after re-ingest: {r.denied}"
    assert "MISSING" not in r.denied and s.registry.open_quarantine() == []
    indexed = [p for p in s.index.scroll_all(s.settings.collection) if p.get("doc_id") == doc_id]
    assert len(indexed) == len(s.content.chunk_ids_for(doc_id))


# ---- Defect 2 / L6.4: only the owner tenant's admin may ingest
@pytest.mark.parametrize("user,ok", [("f1_op", False), ("f1_eng", False), ("f2_admin", False), ("f1_admin", True)])
def test_d2_ingest_requires_owner_admin(api, user, ok):
    s, c, tok = api
    doc_id, text, _ = new_secret_doc(s)
    r = c.post("/ingest", json={"doc_id": doc_id, "text": text}, headers=tok(user))
    assert (r.status_code == 200) is ok, r.text


# ---- Defect 3: bounded mode with T = 0 must behave as strong, whatever the clock resolution
def test_d3_bounded_T0_never_reuses_epoch(monkeypatch):
    s = build_system(Settings(consistency_mode="bounded", staleness_ms=0))
    seed(s)
    import authz_rag.consistency as cons
    monkeypatch.setattr(cons.time, "monotonic", lambda: 1.0)       # coarse Windows-like tick
    monkeypatch.setattr(cons.time, "perf_counter", lambda: 1.0)
    tr = EpochTracker(s.registry, "bounded", 0)
    e0 = tr.current()
    s.registry.register_document("D-x", "F1", "internal", [AclEntry("tenant", "F1")])
    assert tr.current() == e0 + 1


# ---- Defect 4: bad input fails closed / 4xx, never 500
def test_d4_non_string_doc_id_in_payload_fails_closed():
    s = build_system(Settings(chunk_words=200))
    seed(s)
    cid = s.content.chunk_ids_for("F1-SOP-014")[0] if s.content.chunk_ids_for("F1-SOP-014") else \
        s.index.scroll_all(s.settings.collection)[0]["chunk_id"]
    s.index.set_payload(s.settings.collection, cid, {"doc_id": 12345})
    r = s.gateway.query(U["f2_eng"], "hydraulic press torque calibration code", k=10)
    assert leaks(s, U["f2_eng"], r) == []


@pytest.mark.parametrize("path,body", [
    ("/policy/grant", {"doc_id": "F1-NOPE", "principal_type": "tenant", "principal_id": "F2"}),
    ("/policy/grant", {"doc_id": "F1-SOP-014", "principal_type": "galaxy", "principal_id": "F2"}),
    ("/policy/grant", {"doc_id": "F1-SOP-014", "principal_type": "tenant", "principal_id": ""}),
    ("/policy/reassign", {"doc_id": "F1-NOPE", "new_owner": "F2", "acl": [{"doc_id": "x", "principal_type": "tenant",
                                                                           "principal_id": "F2"}]}),
    ("/policy/reassign", {"doc_id": "F1-SOP-014", "new_owner": "F2", "acl": [{"doc_id": "x",
                                                                              "principal_type": "galaxy",
                                                                              "principal_id": "F2"}]}),
    ("/policy/reassign", {"doc_id": "F1-SOP-014", "new_owner": "F2", "acl": []}),
])
def test_d4_bad_policy_input_is_4xx(api, path, body):
    s, c, tok = api
    r = c.post(path, json=body, headers=tok("platform"))
    assert 400 <= r.status_code < 500, (r.status_code, r.text)


# ---- Defect 5 / L6.3: default keys refused outside dev
def test_d5_default_keys_refused_outside_dev():
    Settings()                                             # dev: allowed
    with pytest.raises(ValueError):
        Settings(env="prod")
    with pytest.raises(ValueError):
        Settings(env="staging", signing_seed=b"x" * 32)    # token key still default
    Settings(env="prod", signing_seed=b"s" * 32, token_key=b"t" * 32)


# ---- Defect 6: owners_at_versions is one query, not one per pair
def test_d6_owners_at_versions_single_query():
    s = build_system(Settings(chunk_words=200))
    seed(s)
    calls = []
    real = s.db.query
    s.db.query = lambda *a, **k: calls.append(a) or real(*a, **k)
    out = s.registry.owners_at_versions([("F1-SOP-014", 1), ("F2-POL-003", 1), ("F3-SPEC-021", 1), ("nope", 1)])
    assert len(calls) == 1
    assert set(out.values()) <= {"F1", "F2", "F3"} and ("nope", 1) not in out


# ---- L6.2: Ed25519 over chunk_id|doc_id|tenant|policy_version; gateway holds only the public key
def test_l62_signature_binds_chunk_id():
    signer = Signer(b"s" * 32)
    v = signer.verifier()
    p = PolicyRecord("D1", "F1", "c", 1, "active", (AclEntry("tenant", "F1"),))
    good = Hint("D1-c000", "D1", "F1", 1, signer.sign("D1-c000", "D1", "F1", 1))
    swapped = Hint("D1-c001", "D1", "F1", 1, good.sig)    # valid sig moved to another chunk
    subj = Subject("u", "F1", "engineer")
    assert decide(subj, good, p, verify=v.verify).allow
    assert decide(subj, swapped, p, verify=v.verify).reason == Reason.TAMPER


def test_l62_gateway_has_no_private_key():
    s = build_system()
    assert isinstance(s.gateway.verifier, Verifier) and not hasattr(s.gateway, "signer")
    assert not hasattr(s.gateway.verifier, "sign")
