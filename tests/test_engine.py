from hypothesis import given, settings, strategies as st

from authz_rag.engine import acl_permits, decide
from authz_rag.models import AclEntry, Hint, PolicyRecord, Reason, Subject
from authz_rag.signing import Signer

SIG = Signer(b"k")
VER = SIG.verifier()
ENG = Subject("u1", "F1", "engineer", "maintenance")
OTHER = Subject("u9", "F2", "engineer", "maintenance")


def pol(owner="F1", v=1, status="active", acl=(AclEntry("tenant", "F1"),)):
    return PolicyRecord("D1", owner, "internal", v, status, tuple(acl))


def hint(tenant="F1", v=1, sig="auto", doc="D1"):
    if sig == "auto":
        sig = SIG.sign("D1-c000", doc, tenant, v)
    return Hint("D1-c000", doc, tenant, v, sig)


def test_allow_and_policy_deny():
    assert decide(ENG, hint(), pol(), verify=VER.verify).allow
    d = decide(OTHER, hint(tenant="F1"), pol(), verify=VER.verify)
    assert not d.allow and d.reason == Reason.POLICY


def test_principal_types():
    for e, ok in [(AclEntry("department", "F1:maintenance"), True), (AclEntry("department", "F2:maintenance"), False),
                  (AclEntry("role", "F1:engineer"), True), (AclEntry("user", "u1"), True),
                  (AclEntry("user", "u2"), False)]:
        assert acl_permits(ENG, (e,)) is ok


def test_missing_and_status():
    assert decide(ENG, hint(), None).reason == Reason.MISSING
    assert decide(ENG, Hint("c", "D1", None, 1, None), pol()).reason == Reason.MISSING
    assert decide(ENG, hint(), pol(status="quarantined")).reason == Reason.QUARANTINED
    assert decide(ENG, hint(), pol(status="retired")).reason == Reason.RETIRED


def test_tamper_vs_mismatch():
    forged = Hint("D1-c000", "D1", "F2", 1, SIG.sign("D1-c000", "D1", "F1", 1))  # tenant rewritten, sig over truth
    assert decide(OTHER, forged, pol(), verify=VER.verify).reason == Reason.TAMPER
    assert decide(OTHER, forged, pol(), verify=None).reason == Reason.MISMATCH  # HMAC ablation


def test_stale_owner_change_and_future_version():
    # doc moved F1 -> F2 at v2; index still says F1@v1 (validly signed at the time)
    d = decide(ENG, hint("F1", 1), pol(owner="F2", v=2, acl=(AclEntry("tenant", "F2"),)),
               owner_at_hint_version="F1", verify=VER.verify)
    assert d.reason == Reason.STALE and not d.allow
    assert decide(ENG, hint("F1", 5), pol(v=2), verify=VER.verify).reason == Reason.MISMATCH


def test_stale_hint_same_owner_still_uses_live_acl():
    d = decide(ENG, hint("F1", 1), pol(v=3), owner_at_hint_version="F1", verify=VER.verify)
    assert d.allow and d.detail == "stale_hint"
    d = decide(ENG, hint("F1", 1), pol(v=3, acl=(AclEntry("tenant", "F9"),)), owner_at_hint_version="F1",
               verify=VER.verify)
    assert not d.allow and d.reason == Reason.POLICY


tenants = st.sampled_from(["F1", "F2", "F3"])
acl_st = st.lists(st.builds(AclEntry, st.sampled_from(["tenant", "department", "role", "user"]),
                            st.sampled_from(["F1", "F2", "F1:maintenance", "F2:engineer", "u1", "u9"])),
                  max_size=4)


@settings(max_examples=3000, deadline=None)
@given(subj_t=tenants, owner=tenants, hint_t=st.one_of(st.none(), tenants), hv=st.one_of(st.none(), st.integers(0, 4)),
       pv=st.integers(1, 4), status=st.sampled_from(["active", "quarantined", "retired"]), acl=acl_st,
       sig_ok=st.booleans(), hist=st.one_of(st.none(), tenants), exists=st.booleans())
def test_allow_implies_all_invariants(subj_t, owner, hint_t, hv, pv, status, acl, sig_ok, hist, exists):
    s = Subject("u1", subj_t, "engineer", "maintenance")
    p = PolicyRecord("D1", owner, "c", pv, status, tuple(acl)) if exists else None
    sig = SIG.sign("D1-c000", "D1", hint_t, hv) if (sig_ok and hint_t and hv is not None) else "bogus"
    d = decide(s, Hint("D1-c000", "D1", hint_t, hv, sig), p, hist, VER.verify)
    if d.allow:
        assert p is not None and p.status == "active"
        assert hint_t == owner, "untrusted tenant hint disagreed with registry yet ALLOW"
        assert VER.verify("D1-c000", "D1", hint_t, hv, sig)
        assert acl_permits(s, p.acl)
