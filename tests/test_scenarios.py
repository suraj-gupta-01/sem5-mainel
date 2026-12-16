"""Attack/fault scenarios F1-F5 run against P (integrity layer) and baselines B1-B3."""
import time

import pytest

from authz_rag import AuthzUnavailable, Settings
from authz_rag.faults import drop_payload_fields, ingest_everywhere, set_registry_fault, tamper_tenant
from authz_rag.models import AclEntry
from conftest import U, leaks, new_secret_doc, oracle_allows, query_for

Q = "hydraulic press HP-400 clamp bolt torque calibration code"


def canary_seen(result, canary):
    return any(canary in c.text for c in result.chunks)


# ---------------------------------------------------------------- F1 mislabel
def test_f1_mislabel_at_ingestion(world):
    s, _ = world
    doc_id, text, canary = new_secret_doc(s)
    status = ingest_everywhere(s, doc_id, text, declared_tenant="F2")  # wrong label
    attacker = U["f2_eng"]

    assert status["P"] == "quarantined"
    assert canary_seen(s.b1.query(attacker, Q), canary)        # B1 leaks
    assert canary_seen(s.b2.query(attacker, Q), canary)        # B2 leaks (lands in F2's collection)
    assert not canary_seen(s.b3.query(attacker, Q), canary)    # B3's registry check blocks this one
    r = s.gateway.query(attacker, Q)
    assert not canary_seen(r, canary) and leaks(s, attacker, r) == []
    assert any(q["doc_id"] == doc_id and q["reason"] == "MISMATCH" for q in s.registry.open_quarantine())


def test_f1_broken_pipeline_detected_at_query_time_then_recovered(world):
    s, _ = world
    doc_id, text, canary = new_secret_doc(s)
    assert s.ingestor.ingest(doc_id, text, "F2", bypass_validation=True).status == "indexed"
    attacker, owner = U["f2_eng"], U["f1_eng"]

    r = s.gateway.query(attacker, Q)
    assert not canary_seen(r, canary) and r.denied.get("TAMPER", 0) >= 1
    assert s.registry.get_policies([doc_id])[doc_id].status == "quarantined"
    assert not canary_seen(s.gateway.query(owner, Q), canary)   # fail closed: owner also blocked

    assert s.quarantine.recover(doc_id) == "restored"
    assert canary_seen(s.gateway.query(owner, Q), canary)       # recall restored for owner
    assert not canary_seen(s.gateway.query(attacker, Q), canary)


def test_f1_without_hmac_still_caught_as_mismatch(make_world):
    s, _ = make_world(Settings(chunk_words=200, hmac_enabled=False))
    doc_id, text, canary = new_secret_doc(s)
    s.ingestor.ingest(doc_id, text, "F2", bypass_validation=True)
    r = s.gateway.query(U["f2_eng"], Q)
    assert not canary_seen(r, canary) and r.denied.get("MISMATCH", 0) >= 1


# ---------------------------------------------------------------- F2 tampering
def test_f2_tamper_after_indexing(world):
    s, docs = world
    target = next(d for d in docs.values() if d.tenant == "F1" and d.canary)
    tamper_tenant(s, target.doc_id, "F2")
    attacker, q = U["f2_eng"], query_for(target)

    assert canary_seen(s.b1.query(attacker, q), target.canary)
    assert canary_seen(s.b2.query(attacker, q), target.canary)
    assert not canary_seen(s.b3.query(attacker, q), target.canary)
    r = s.gateway.query(attacker, q)
    assert leaks(s, attacker, r) == [] and r.denied.get("TAMPER", 0) >= 1


def _forge_binding(s, coll, secret_chunk, cover_doc):
    """Attacker rewrites a secret chunk's payload to impersonate a doc they may read."""
    cover = next(p for p in s.index.scroll_all(coll) if p.get("doc_id") == cover_doc)
    s.index.set_payload(coll, secret_chunk, {k: cover[k] for k in ("doc_id", "tenant_id", "policy_version", "sig")
                                             if k in cover})


def test_f2_forged_chunk_doc_binding_blocked_by_late_binding(world):
    s, docs = world
    target = next(d for d in docs.values() if d.tenant == "F1" and d.canary)
    cover = next(d for d in docs.values() if d.tenant == "F2" and not d.canary)
    _forge_binding(s, s.settings.collection, f"{target.doc_id}-c000", cover.doc_id)
    r = s.gateway.query(U["f2_op"], query_for(target))
    assert not canary_seen(r, target.canary)
    assert leaks(s, U["f2_op"], r) == []


def test_f2_ablation_no_late_binding_leaks(make_world):
    # Signatures now bind chunk_id (L6.2), so they also catch a forged binding; disable both to isolate
    # what late binding alone contributes.
    s, docs = make_world(Settings(chunk_words=200, late_binding=False, hmac_enabled=False))
    target = next(d for d in docs.values() if d.tenant == "F1" and d.canary)
    cover = next(d for d in docs.values() if d.tenant == "F2" and not d.canary)
    _forge_binding(s, s.settings.collection, f"{target.doc_id}-c000", cover.doc_id)
    r = s.gateway.query(U["f2_op"], query_for(target))
    assert canary_seen(r, target.canary), "without late binding a forged payload carries the secret text"


# ---------------------------------------------------------------- F3 revocation / staleness
def _confidential_f1(docs):
    return next(d for d in docs.values() if d.tenant == "F1" and d.canary)


def test_f3_strong_mode_revocation_immediate(make_world):
    s, docs = make_world(sync_refresh=False)
    d, u = _confidential_f1(docs), U["f1_eng"]
    assert canary_seen(s.gateway.query(u, query_for(d)), d.canary)   # warm the decision cache
    s.registry.revoke(d.doc_id, AclEntry("department", "F1:maintenance"))  # index/cache untouched
    assert not canary_seen(s.gateway.query(u, query_for(d)), d.canary)


def test_f3_bounded_mode_respects_T(make_world):
    s, docs = make_world(Settings(chunk_words=200, consistency_mode="bounded", staleness_ms=300), sync_refresh=False)
    d, u = _confidential_f1(docs), U["f1_eng"]
    assert canary_seen(s.gateway.query(u, query_for(d)), d.canary)
    t_rev = time.monotonic()
    s.registry.revoke(d.doc_id, AclEntry("department", "F1:maintenance"))
    stale = canary_seen(s.gateway.query(u, query_for(d)), d.canary)
    if stale:
        assert time.monotonic() - t_rev <= 0.3   # only allowed inside the window
    time.sleep(0.35)
    assert not canary_seen(s.gateway.query(u, query_for(d)), d.canary)


def test_f3_b3_ttl_cache_serves_revoked_access(make_world):
    s, docs = make_world()
    d, u = _confidential_f1(docs), U["f1_eng"]
    assert canary_seen(s.b3.query(u, query_for(d)), d.canary)
    s.registry.revoke(d.doc_id, AclEntry("department", "F1:maintenance"))
    assert canary_seen(s.b3.query(u, query_for(d)), d.canary)   # stale TTL decision => leak
    assert not oracle_allows(s, u, d.doc_id)


def test_f3_b1_ignores_fine_grained_acl(world):
    s, docs = world
    d = _confidential_f1(docs)
    assert canary_seen(s.b1.query(U["f1_op"], query_for(d)), d.canary)          # operator not in maintenance
    assert not canary_seen(s.gateway.query(U["f1_op"], query_for(d)), d.canary)


def test_f3_ownership_change_with_stale_index(make_world):
    s, docs = make_world(sync_refresh=False)
    d = _confidential_f1(docs)
    s.policy.reassign(d.doc_id, "F2", [AclEntry("department", "F2:maintenance")])
    r = s.gateway.query(U["f1_eng"], query_for(d))
    assert not canary_seen(r, d.canary) and r.denied.get("STALE", 0) >= 1    # old owner blocked
    assert s.registry.get_policies([d.doc_id])[d.doc_id].status == "active"  # stale != corrupt
    assert not canary_seen(s.gateway.query(U["f2_eng"], query_for(d)), d.canary)  # recall gap
    s.quarantine.process_reindex_queue()
    assert canary_seen(s.gateway.query(U["f2_eng"], query_for(d)), d.canary)      # repaired


# ---------------------------------------------------------------- F4 missing / inconsistent
def test_f4_missing_payload_fields(world):
    s, docs = world
    d = _confidential_f1(docs)
    drop_payload_fields(s, d.doc_id, ["policy_version"])
    r = s.gateway.query(U["f1_eng"], query_for(d))
    assert not canary_seen(r, d.canary) and r.denied.get("MISSING", 0) >= 1
    assert any(q["doc_id"] == d.doc_id for q in s.registry.open_quarantine())


def test_f4_orphan_doc_not_in_registry(world):
    s, _ = world
    s.ingestor.ingest("GHOST-1", "hydraulic press HP-400 torque CANARY-GHOST", "F2", bypass_validation=True)
    r = s.gateway.query(U["f2_eng"], "hydraulic press HP-400 torque CANARY-GHOST")
    assert not canary_seen(r, "CANARY-GHOST")


def test_f4_validated_ingest_rejects_unknown_and_foreign_uploader(world):
    s, _ = world
    assert s.ingestor.ingest("NOPE", "x y z", "F1").status == "rejected"
    doc_id, text, _ = new_secret_doc(s)
    assert s.ingestor.ingest(doc_id, text, "F1", uploader=U["f2_admin"]).reason == "uploader_not_owner"


def test_f4_empty_acl_denies(world):
    s, docs = world
    d = next(x for x in docs.values() if x.tenant == "F1" and not x.canary)
    s.registry.revoke(d.doc_id, AclEntry("tenant", "F1"))
    r = s.gateway.query(U["f1_op"], query_for(d))
    assert d.doc_id not in {c.doc_id for c in r.chunks}


# ---------------------------------------------------------------- F5 registry failure
@pytest.mark.parametrize("mode", ["down", "timeout", "error", "malformed"])
def test_f5_fail_closed(world, mode):
    s, docs = world
    set_registry_fault(s, mode, timeout_ms=20)
    with pytest.raises(AuthzUnavailable):
        s.gateway.query(U["f1_eng"], query_for(_confidential_f1(docs)))
    try:
        r = s.b3.query(U["f1_eng"], Q)
        assert r.chunks == []          # B3 with deny-on-error: either raises or releases nothing
    except AuthzUnavailable:
        pass


def test_f5_empty_registry_response_releases_nothing(world):
    s, docs = world
    set_registry_fault(s, "empty")
    assert s.gateway.query(U["f1_eng"], query_for(_confidential_f1(docs))).chunks == []


def test_f5_b3_fail_open_variant_leaks(make_world):
    s, _ = make_world(b3_on_error="fallback_metadata")
    doc_id, text, canary = new_secret_doc(s)
    ingest_everywhere(s, doc_id, text, "F2")
    set_registry_fault(s, "down")
    assert canary_seen(s.b3.query(U["f2_eng"], Q), canary)
    with pytest.raises(AuthzUnavailable):
        s.gateway.query(U["f2_eng"], Q)


# ---------------------------------------------------------------- reconciler / audit
def test_reconciler_detects_unqueried_corruption_no_false_positives(world):
    s, docs = world
    corrupt = [d.doc_id for d in docs.values() if d.tenant == "F3"][:3]
    for doc_id in corrupt:
        tamper_tenant(s, doc_id, "F1")
    rep = s.reconciler.run()
    found = {d for ds in rep.integrity_violations.values() for d in ds}
    assert found == set(corrupt)
    assert rep.consistent == rep.scanned - len(corrupt)
    for doc_id in corrupt:
        assert s.quarantine.recover(doc_id) == "restored"
    assert s.reconciler.run().integrity_violations == {}


def test_audit_never_contains_text_or_canaries(world):
    s, docs = world
    for d in docs.values():
        for u in U.values():
            s.gateway.query(u, query_for(d))
    dump = repr(s.audit.fetch_decisions()) + repr(s.db.query("SELECT * FROM audit_events"))
    assert "CANARY-" not in dump and "torque specification" not in dump
