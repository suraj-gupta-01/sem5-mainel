"""Quarantine & Recovery Manager (C6), Reconciler (C7) and PolicyService (admin changes).

Hints are always (re)written from the registry, never from submitted metadata.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Optional

from .config import Settings
from .embeddings import Embedder
from .engine import check_integrity
from .hybrid import bm25_doc_vector
from .index import VectorIndex
from .obs import LEDGER_MISMATCH
from .models import INTEGRITY_REASONS, AclEntry, Hint, PolicyRecord, Reason
from .registry import PolicyRegistry, RegistryError
from .signing import Signer, Verifier
from .stores import AuditLog, ContentStore


def hint_from_payload(p: dict) -> Hint:
    def s(key):  # untrusted payload: wrong-typed fields count as missing (defect 4)
        v = p.get(key)
        return v if isinstance(v, str) else None
    v = p.get("policy_version")
    return Hint(chunk_id=s("chunk_id") or "", doc_id=s("doc_id"), tenant_id=s("tenant_id"),
                policy_version=v if isinstance(v, int) and not isinstance(v, bool) else None, sig=s("sig"))


def trusted_payload(chunk_id: str, rec: PolicyRecord, signer: Signer, text: Optional[str] = None) -> dict:
    p = {"chunk_id": chunk_id, "doc_id": rec.doc_id, "tenant_id": rec.owner_tenant,
         "policy_version": rec.policy_version,
         "sig": signer.sign(chunk_id, rec.doc_id, rec.owner_tenant, rec.policy_version)}
    if text is not None:
        p["text"] = text
    return p


class QuarantineManager:
    def __init__(self, s: Settings, registry: PolicyRegistry, content: ContentStore, index: VectorIndex,
                 embedder: Embedder, signer: Signer, audit: AuditLog):
        self.s, self.registry, self.content, self.index = s, registry, content, index
        self.embedder, self.signer, self.audit = embedder, signer, audit
        self.reindex_queue: set[str] = set()
        self._lock = threading.Lock()
        self.ledger = None                     # LedgerService, when a ledger is configured

    def quarantine(self, doc_id: str, reason: Reason, observed: dict, expected: dict,
                   policy: Optional[PolicyRecord]) -> None:
        self.registry.record_quarantine(doc_id, reason.value, observed, expected,
                                        policy.policy_version if policy else None)
        if policy is not None and policy.status == "active":
            self.registry.set_status(doc_id, "quarantined")
            if self.ledger is not None and reason != Reason.LEDGER:
                self.ledger.after(doc_id, "quarantine")
        self.audit.event("quarantine", {"doc_id": doc_id, "reason": reason.value})

    def flag_reindex(self, doc_id: str) -> None:
        with self._lock:
            self.reindex_queue.add(doc_id)

    def rebuild_doc(self, rec: PolicyRecord, collection: Optional[str] = None) -> int:
        """Re-embed the doc's chunks from the content store and upsert registry-derived hints."""
        collection = collection or self.s.collection
        ids = self.content.chunk_ids_for(rec.doc_id)
        texts = self.content.get_texts(ids)
        ordered = [(cid, texts[cid]) for cid in ids if cid in texts]
        self.index.delete_doc(collection, rec.doc_id)  # drop any stray/forged points
        if not ordered:
            return 0
        inputs = self.content.embedding_inputs(cid for cid, _ in ordered)
        vecs = self.embedder.embed([inputs[cid] for cid, _ in ordered])
        self.index.upsert(collection, [
            (cid, v, trusted_payload(cid, rec, self.signer, None if self.s.late_binding else t))
            for (cid, t), v in zip(ordered, vecs)],
            sparse=[bm25_doc_vector(inputs[cid]) for cid, _ in ordered] if self.s.hybrid else None)
        return len(ordered)

    def refresh_hints(self, doc_id: str) -> int:
        """Cheap path: rewrite payload hints only (no re-embedding)."""
        rec = self.registry.get_policies([doc_id]).get(doc_id)
        if rec is None:
            return 0
        n = 0
        for cid in self.content.chunk_ids_for(doc_id):
            p = trusted_payload(cid, rec, self.signer)
            p.pop("chunk_id")
            try:
                self.index.set_payload(self.s.collection, cid, p)
                n += 1
            except Exception:  # chunk not in index (e.g. held back at ingestion)
                continue
        with self._lock:
            self.reindex_queue.discard(doc_id)
        return n

    def process_reindex_queue(self) -> int:
        with self._lock:
            todo = list(self.reindex_queue)
        return sum(self.refresh_hints(d) for d in todo)

    def recover(self, doc_id: str) -> str:
        """Re-validate against the registry, rebuild trusted index entries, un-quarantine."""
        try:
            rec = self.registry.get_policies([doc_id]).get(doc_id)
        except RegistryError:
            return "deferred_registry_unavailable"
        if rec is None:
            self.index.delete_doc(self.s.collection, doc_id)
            self.registry.resolve_quarantine(doc_id, "removed_no_registry_record")
            return "removed_no_registry_record"
        if not rec.acl:
            return "blocked_missing_acl"
        if rec.status == "retired":
            return "blocked_retired"
        if self.ledger is not None:
            # Never let recovery launder a registry the ledger disagrees with: the operator must first
            # restore the registry to the ledger's attested state (status aside).
            diff = {k: v for k, v in self.ledger.verify(doc_id)["diff"].items() if k != "status"}
            if diff:
                return "blocked_ledger_mismatch"
        n = self.rebuild_doc(rec)
        if rec.status == "quarantined":
            self.registry.set_status(doc_id, "active")
            if self.ledger is not None:
                self.ledger.after(doc_id, "recover")
        self.registry.resolve_quarantine(doc_id, f"restored:{n}_chunks")
        self.audit.event("recover", {"doc_id": doc_id, "chunks": n})
        return "restored"


@dataclass
class ReconcileReport:
    scanned: int = 0
    consistent: int = 0
    integrity_violations: dict[str, list[str]] = field(default_factory=dict)  # reason -> doc_ids
    stale_refreshed: list[str] = field(default_factory=list)


class Reconciler:
    """Background diff of every index payload against the registry."""

    def __init__(self, s: Settings, registry: PolicyRegistry, index: VectorIndex, verifier: Verifier,
                 qm: QuarantineManager):
        self.s, self.registry, self.index, self.verifier, self.qm = s, registry, index, verifier, qm

    def run(self, repair_stale: bool = True) -> ReconcileReport:
        payloads = self.index.scroll_all(self.s.collection)
        hints = [hint_from_payload(p) for p in payloads]
        policies = self.registry.get_policies(h.doc_id for h in hints if h.doc_id)
        owners = self.registry.owners_at_versions((h.doc_id, h.policy_version) for h in hints)
        verify = self.verifier.verify if self.s.hmac_enabled else None
        rep = ReconcileReport(scanned=len(hints))
        flagged: dict[str, tuple[Reason, Hint]] = {}
        stale: set[str] = set()
        for h in hints:
            pol = policies.get(h.doc_id) if h.doc_id else None
            d = check_integrity(h, pol, owners.get((h.doc_id, h.policy_version)), verify)
            if d is None:
                rep.consistent += 1
                if pol and h.policy_version != pol.policy_version:
                    stale.add(pol.doc_id)
            elif d.reason == Reason.STALE:
                stale.add(h.doc_id)
            elif d.reason in INTEGRITY_REASONS:
                key = h.doc_id or f"<orphan:{h.chunk_id}>"
                flagged.setdefault(key, (d.reason, h))
        for doc_id, (reason, h) in flagged.items():
            rep.integrity_violations.setdefault(reason.value, []).append(doc_id)
            pol = policies.get(doc_id)
            self.qm.quarantine(doc_id, reason, {"tenant_id": h.tenant_id, "policy_version": h.policy_version},
                               {"owner": pol.owner_tenant if pol else None,
                                "policy_version": pol.policy_version if pol else None}, pol)
        if repair_stale:
            for d in stale - set(flagged):
                self.qm.refresh_hints(d)
                rep.stale_refreshed.append(d)
        return rep


class PolicyService:
    """Admin-facing policy changes. By default hints are refreshed synchronously after each change;
    experiments disable this to create stale-index conditions (F3)."""

    def __init__(self, registry: PolicyRegistry, qm: QuarantineManager, sync_refresh: bool = True, ledger=None):
        self.registry, self.qm, self.sync_refresh, self.ledger = registry, qm, sync_refresh, ledger
        self.ledger_check = None              # LedgerReconciler.run, called per document after each change

    def _after(self, doc_id: str) -> None:
        if self.sync_refresh:
            self.qm.refresh_hints(doc_id)
        else:
            self.qm.flag_reindex(doc_id)

    def _check(self, doc_id: str) -> None:
        if self.ledger_check is not None:
            self.ledger_check([doc_id])        # PRD rule 5: reconcile after each change

    # With a ledger: grant and reassign commit on the ledger first (may raise LedgerPending);
    # revoke applies at once and is anchored after, so access-reducing changes never wait.
    def grant(self, doc_id: str, e: AclEntry) -> int:
        if self.ledger is not None:
            self.ledger.grant(doc_id, e)
            ep = self.registry.get_epoch()
        else:
            ep = self.registry.grant(doc_id, e)
        self._after(doc_id)
        self._check(doc_id)
        return ep

    def revoke(self, doc_id: str, e: AclEntry) -> int:
        pre = self.ledger.state(doc_id) if self.ledger is not None else None
        ep = self.registry.revoke(doc_id, e)
        self._after(doc_id)
        if self.ledger is not None:
            self.ledger.after(doc_id, "revoke", pre=pre)
        self._check(doc_id)
        return ep

    def reassign(self, doc_id: str, owner: str, acl: list[AclEntry]) -> int:
        if self.ledger is not None:
            self.ledger.reassign(doc_id, owner, acl)
            ep = self.registry.get_epoch()
        else:
            ep = self.registry.reassign(doc_id, owner, acl)
        self._after(doc_id)
        self._check(doc_id)
        return ep

    def register(self, doc_id: str, owner: str, classification: str, acl: list[AclEntry]) -> int:
        if self.ledger is not None:
            self.ledger.register(doc_id, owner, classification, acl)
            return self.registry.get_epoch()
        return self.registry.register_document(doc_id, owner, classification, acl)

    def retire(self, doc_id: str) -> int:
        ep = self.registry.set_status(doc_id, "retired")
        if self.ledger is not None:
            self.ledger.after(doc_id, "retire")
        return ep


class LedgerReconciler:
    """F7: compare registry (and current content hash) with the ledger; quarantine on mismatch.
    Runs nightly and after each change (PRD rule 5); flushes queued anchors first."""

    def __init__(self, registry: PolicyRegistry, ledger, qm: QuarantineManager, audit: AuditLog):
        self.registry, self.ledger, self.qm, self.audit = registry, ledger, qm, audit

    def run(self, doc_ids: Optional[list[str]] = None) -> dict:
        """All documents (nightly), or just ``doc_ids`` (after each change)."""
        from .ledger import LedgerUnavailable
        out = {"flushed": 0, "scanned": 0, "mismatched": [], "skipped_pending": [], "ledger_unavailable": False}
        try:
            out["flushed"] = self.ledger.flush()
            pending = self.ledger.pending_docs()
            recs = self.registry.list_documents() if doc_ids is None else \
                list(self.registry.get_policies(doc_ids).values())
            for rec in recs:
                if rec.doc_id in pending:
                    out["skipped_pending"].append(rec.doc_id)     # legitimately ahead of the ledger
                    continue
                out["scanned"] += 1
                diff = self.ledger.verify(rec.doc_id)["diff"]
                if diff:
                    out["mismatched"].append(rec.doc_id)
                    self.qm.quarantine(rec.doc_id, Reason.LEDGER, diff, {"ledger": "attested state"}, rec)
                    self.audit.event("ledger_mismatch", {"doc_id": rec.doc_id, "fields": sorted(diff)})
                    LEDGER_MISMATCH.inc()
        except LedgerUnavailable:
            out["ledger_unavailable"] = True
        return out
