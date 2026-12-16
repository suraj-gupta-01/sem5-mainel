"""Authorization Decision Engine (C3).

Pure functions, no I/O, so the core can be property-tested exhaustively.
Deny by default: the only path to ALLOW is a positive match in the authoritative ACL
after every integrity check has passed.
"""
from __future__ import annotations

from typing import Callable, Optional

from .models import AclEntry, Decision, Hint, PolicyRecord, Reason, Subject

SigVerifier = Callable[[str, Optional[str], Optional[str], Optional[int], Optional[str]], bool]


def acl_permits(subject: Subject, acl: tuple[AclEntry, ...]) -> bool:
    for e in acl:
        if e.principal_type == "user" and e.principal_id == subject.user_id:
            return True
        if e.principal_type == "tenant" and e.principal_id == subject.tenant_id:
            return True
        if (e.principal_type == "department" and subject.department
                and e.principal_id == f"{subject.tenant_id}:{subject.department}"):
            return True
        if e.principal_type == "role" and e.principal_id == f"{subject.tenant_id}:{subject.role}":
            return True
    return False


def check_integrity(hint: Hint, policy: Optional[PolicyRecord], owner_at_hint_version: Optional[str],
                    verify: Optional[SigVerifier]) -> Optional[Decision]:
    """Subject-independent checks. Returns a DENY decision, or None if the hint is consistent."""
    if policy is None:
        return Decision(False, Reason.MISSING, "no_registry_record")
    if policy.status == "quarantined":
        return Decision(False, Reason.QUARANTINED)
    if policy.status == "retired":
        return Decision(False, Reason.RETIRED)
    if hint.doc_id is None or hint.tenant_id is None or hint.policy_version is None:
        return Decision(False, Reason.MISSING, "payload_incomplete")
    if hint.doc_id != policy.doc_id:
        return Decision(False, Reason.MISMATCH, "doc_id")
    if not isinstance(hint.policy_version, int) or hint.policy_version < 1 \
            or hint.policy_version > policy.policy_version:
        return Decision(False, Reason.MISMATCH, "policy_version_out_of_range")
    if verify is not None and not verify(hint.chunk_id, hint.doc_id, hint.tenant_id, hint.policy_version, hint.sig):
        return Decision(False, Reason.TAMPER, "bad_signature")
    if hint.tenant_id != policy.owner_tenant:
        if hint.policy_version < policy.policy_version and owner_at_hint_version == hint.tenant_id:
            return Decision(False, Reason.STALE, "owner_changed_since_index")
        return Decision(False, Reason.MISMATCH,
                        f"tenant_hint={hint.tenant_id} registry_owner={policy.owner_tenant}")
    return None


def decide(subject: Subject, hint: Hint, policy: Optional[PolicyRecord],
           owner_at_hint_version: Optional[str] = None,
           verify: Optional[SigVerifier] = None) -> Decision:
    bad = check_integrity(hint, policy, owner_at_hint_version, verify)
    if bad is not None:
        return bad
    assert policy is not None
    if acl_permits(subject, policy.acl):
        detail = "stale_hint" if hint.policy_version != policy.policy_version else ""
        return Decision(True, Reason.ALLOW, detail)
    return Decision(False, Reason.POLICY)
