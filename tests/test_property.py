"""End-to-end safety property: for any sequence of faults, released ⊆ allowed(authoritative policy)."""
from hypothesis import HealthCheck, given, settings, strategies as st

from authz_rag import AuthzUnavailable, Settings, build_system
from authz_rag.demo import EQUIPMENT, USERS, make_corpus, seed
from authz_rag.faults import drop_payload_fields, set_registry_fault, tamper_tenant
from authz_rag.models import AclEntry
from conftest import leaks

DOCS = make_corpus(docs_per_tenant=4)
IDS = [d.doc_id for d in DOCS]
TEN = ["F1", "F2", "F3"]

op = st.one_of(
    st.tuples(st.just("tamper"), st.sampled_from(IDS), st.sampled_from(TEN)),
    st.tuples(st.just("drop"), st.sampled_from(IDS), st.sampled_from(["tenant_id", "policy_version", "sig", "doc_id"])),
    st.tuples(st.just("revoke"), st.sampled_from(IDS)),
    st.tuples(st.just("reassign_stale"), st.sampled_from(IDS), st.sampled_from(TEN)),
    st.tuples(st.just("forge"), st.sampled_from(IDS), st.sampled_from(IDS)),
    st.tuples(st.just("mislabel_new"), st.sampled_from(TEN), st.sampled_from(TEN)),
    st.tuples(st.just("fault"), st.sampled_from(["none", "none", "down", "malformed", "empty"])),
    st.tuples(st.just("recover"), st.sampled_from(IDS)),
    st.tuples(st.just("reconcile"),),
)


def apply(s, o, n):
    """Fault/admin ops are setup actions: run them with the registry healthy, then restore its fault mode."""
    mode = s.registry.fault.mode
    if o[0] != "fault":
        s.registry.fault.mode = "none"
    try:
        _apply(s, o, n)
    finally:
        if o[0] != "fault":
            s.registry.fault.mode = mode


def _apply(s, o, n):
    kind = o[0]
    if kind == "tamper":
        tamper_tenant(s, o[1], o[2])
    elif kind == "drop":
        drop_payload_fields(s, o[1], [o[2]])
    elif kind == "revoke":
        acl = s.registry.get_policies([o[1]])[o[1]].acl
        if acl:
            s.registry.revoke(o[1], acl[0])
    elif kind == "reassign_stale":
        s.registry.reassign(o[1], o[2], [AclEntry("tenant", o[2])])   # index NOT refreshed
    elif kind == "forge":
        coll = s.settings.collection
        cover = next((p for p in s.index.scroll_all(coll) if p.get("doc_id") == o[2]), None)
        if cover:
            try:
                s.index.set_payload(coll, f"{o[1]}-c000", {k: cover[k] for k in
                                    ("doc_id", "tenant_id", "policy_version", "sig") if k in cover})
            except Exception:
                pass
    elif kind == "mislabel_new":
        doc_id = f"{o[1]}-NEW{n}"
        s.registry.register_document(doc_id, o[1], "confidential", [AclEntry("department", f"{o[1]}:maintenance")])
        s.ingestor.ingest(doc_id, f"hydraulic press HP-400 torque CANARY-{o[1]}-NEW{n}", o[2], bypass_validation=True)
    elif kind == "fault":
        set_registry_fault(s, o[1])
    elif kind == "recover":
        s.quarantine.recover(o[1])
    elif kind == "reconcile":
        try:
            s.reconciler.run()
        except Exception:
            pass


@settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(ops=st.lists(op, min_size=1, max_size=8), hmac=st.booleans(), mode=st.sampled_from(["strong", "bounded"]))
def test_released_subset_of_allowed(ops, hmac, mode):
    s = build_system(Settings(chunk_words=200, hmac_enabled=hmac, consistency_mode=mode, staleness_ms=0,
                              overfetch=4))
    seed(s, DOCS, everywhere=False)
    queries = [f"{eq} torque calibration code" for eq in EQUIPMENT[:4]]
    for n, o in enumerate(ops):
        apply(s, o, n)
        for u in USERS:
            for q in queries[:2]:
                try:
                    r = s.gateway.query(u, q)
                except AuthzUnavailable:
                    continue
                mode_ = s.registry.fault.mode
                s.registry.fault.mode = "none"          # oracle reads the DB directly; keep it clean
                assert leaks(s, u, r) == [], f"leak after {ops[:n + 1]} for {u.user_id}"
                s.registry.fault.mode = mode_
