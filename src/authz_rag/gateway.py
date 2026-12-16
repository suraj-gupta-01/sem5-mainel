"""Policy-Enforced Retrieval Gateway (C4): the enforcement boundary.

Invariant: text for a chunk is fetched/returned only if the decision for
(subject, chunk) under the current epoch is ALLOW. Any registry failure aborts the
whole request with AuthzUnavailable and releases nothing.
"""
from __future__ import annotations

import time
import uuid
from collections import Counter
from typing import Callable, Optional

from .config import Settings
from .consistency import DecisionCache, EpochTracker
from .embeddings import Embedder
from .engine import decide
from .index import VectorIndex
from .models import (INTEGRITY_REASONS, AuthzUnavailable, Decision, QueryResult, Reason,
                     RetrievedChunk, Subject)
from .quarantine import QuarantineManager, hint_from_payload
from .registry import PolicyRegistry, RegistryError, validate_record
from .signing import Verifier
from .stores import AuditLog, ContentStore


class IntegrityGateway:
    name = "P"

    def __init__(self, s: Settings, registry: PolicyRegistry, content: ContentStore, index: VectorIndex,
                 embedder: Embedder, verifier: Verifier, audit: AuditLog, qm: QuarantineManager):
        self.s, self.registry, self.content, self.index = s, registry, content, index
        self.embedder, self.verifier, self.audit, self.qm = embedder, verifier, audit, qm
        self.epochs = EpochTracker(registry, s.consistency_mode, s.staleness_ms)
        self.cache = DecisionCache()

    def _fail(self, rid: str, subject: Subject, why: str) -> AuthzUnavailable:
        self.audit.event("fail_closed", {"request_id": rid, "user_id": subject.user_id, "why": why})
        return AuthzUnavailable(why)

    def query(self, subject: Subject, text: str, k: Optional[int] = None,
              accept: Optional[Callable[[str], bool]] = None) -> QueryResult:
        """``accept(doc_id)``: optional user-chosen metadata filter (L4.4), applied only to chunks that
        were already ALLOWed, using trusted metadata; it can narrow the result, never widen it."""
        k = k or self.s.k
        rid = uuid.uuid4().hex
        t = {"start": time.perf_counter()}

        try:
            epoch = self.epochs.current()
            shared = self.registry.shared_with(subject)
        except RegistryError as e:
            raise self._fail(rid, subject, f"epoch: {e}") from e
        t["epoch"] = time.perf_counter()

        vec = self.embedder.embed([text])[0]
        # Adaptive over-fetch (L4.3): if fewer than k chunks survive authorization while the index may
        # hold more candidates, search again with double the limit, up to k * overfetch_max.
        limit = k * self.s.overfetch
        while True:
            cands = self._search(subject, vec, text, limit, shared)   # hints only; never trusted
            t["search"] = time.perf_counter()
            last = len(cands) < limit or limit >= k * self.s.overfetch_max
            res = self._authorize(subject, cands, epoch, rid, k, t, record=last, accept=accept)
            if last or len(res.chunks) >= k:
                if not last:
                    self._audit(rid, subject, res, epoch)
                return res
            limit *= 2

    def _search(self, subject: Subject, vec: list[float], text: str, limit: int, shared: list[str]) -> list:
        if self.s.hybrid:
            return self.index.hybrid_search(self.s.collection, vec, text, limit, self.s.rrf_k,
                                            tenant_hint=subject.tenant_id, extra_doc_ids=shared)
        return self.index.search(self.s.collection, vec, limit=limit, tenant_hint=subject.tenant_id,
                                 extra_doc_ids=shared)

    def _audit(self, rid: str, subject: Subject, res: QueryResult, epoch: int) -> None:
        self.audit.decisions([self.audit.row(rid, self.name, subject, cid, doc, d, epoch)
                              for cid, doc, d in res.decisions])

    def _authorize(self, subject: Subject, cands: list, epoch: int, rid: str, k: int, t: dict,
                   record: bool, accept: Optional[Callable[[str], bool]] = None) -> QueryResult:
        hints = [(hint_from_payload(p), score, p) for p, score in cands]
        decisions: list[Optional[Decision]] = [None] * len(hints)
        todo: list[int] = []
        for i, (h, _, _) in enumerate(hints):
            cached = self.cache.get(subject.user_id, h, epoch) if self.s.decision_cache else None
            if cached is not None:
                decisions[i] = cached
            else:
                todo.append(i)

        policies = {}
        if todo:
            try:
                policies = self.registry.get_policies(hints[i][0].doc_id for i in todo if hints[i][0].doc_id)
                owners = self.registry.owners_at_versions(
                    (hints[i][0].doc_id, hints[i][0].policy_version) for i in todo)
            except RegistryError as e:
                raise self._fail(rid, subject, f"policies: {e}") from e
            if not all(validate_record(r) for r in policies.values()):
                raise self._fail(rid, subject, "registry returned invalid records")
            verify = self.verifier.verify if self.s.hmac_enabled else None
            for i in todo:
                h = hints[i][0]
                pol = policies.get(h.doc_id) if h.doc_id else None
                d = decide(subject, h, pol, owners.get((h.doc_id, h.policy_version)), verify)
                decisions[i] = d
                if self.s.decision_cache:
                    self.cache.put(subject.user_id, h, epoch, d)

        # Late content binding: the trusted content store's chunk->doc binding must agree with the
        # hint that was authorized; otherwise a forged chunk_id could pull another doc's text.
        records = {}
        corrupt_key: dict[int, str] = {}   # index -> doc to quarantine (the doc whose entry is corrupt)
        if self.s.late_binding:
            records = self.content.get_records(h.chunk_id for h, _, _ in hints)
            for i, (h, _, _) in enumerate(hints):
                d = decisions[i]
                if d and d.allow:
                    rec = records.get(h.chunk_id)
                    if rec is None:
                        decisions[i] = Decision(False, Reason.MISSING, "chunk_not_in_content_store")
                    elif rec[0] != h.doc_id:
                        decisions[i] = Decision(False, Reason.MISMATCH, "chunk_doc_binding")
                        corrupt_key[i] = rec[0]

        # Fail closed per document: if any entry of a doc shows an integrity violation in this
        # request, no chunk of that doc is released in this request either.
        bad_docs = {corrupt_key.get(i, h.doc_id) for i, (h, _, _) in enumerate(hints)
                    if decisions[i].reason in INTEGRITY_REASONS}
        for i, (h, _, _) in enumerate(hints):
            true_doc = records[h.chunk_id][0] if h.chunk_id in records else h.doc_id
            if decisions[i].allow and (h.doc_id in bad_docs or true_doc in bad_docs):
                decisions[i] = Decision(False, Reason.QUARANTINED, "sibling_integrity_violation")
        t["decide"] = time.perf_counter()

        # integrity side effects (after decisions, so this request is unaffected by ordering)
        if self.s.auto_quarantine:
            seen = set()
            for i, (h, _, _) in enumerate(hints):
                d = decisions[i]
                key = corrupt_key.get(i) or h.doc_id or h.chunk_id
                if key in seen:
                    continue
                if d.reason in INTEGRITY_REASONS:
                    seen.add(key)
                    pol = policies.get(key)
                    if pol is None and key in corrupt_key.values():
                        try:
                            pol = self.registry.get_policies([key]).get(key)
                        except RegistryError:
                            pol = None  # request already decided; quarantine row still recorded
                    self.qm.quarantine(key, d.reason,
                                       {"tenant_id": h.tenant_id, "policy_version": h.policy_version},
                                       {"owner": pol.owner_tenant if pol else None,
                                        "policy_version": pol.policy_version if pol else None}, pol)
                elif d.reason == Reason.STALE or (d.allow and d.detail == "stale_hint"):
                    seen.add(key)
                    self.qm.flag_reindex(h.doc_id)

        allowed = [(h, score, p) for i, (h, score, p) in enumerate(hints)
                   if decisions[i].allow and (accept is None or accept(h.doc_id))][:k]
        chunks = []
        for h, score, p in allowed:
            text = records[h.chunk_id][1] if self.s.late_binding else p.get("text", "")
            chunks.append(RetrievedChunk(h.chunk_id, h.doc_id or "", text, score))
        t["fetch"] = time.perf_counter()

        denied = Counter(d.reason.value for d in decisions if not d.allow)
        timings = {"epoch": t["epoch"] - t["start"], "search": t["search"] - t["epoch"],
                   "decide": t["decide"] - t["search"], "fetch": t["fetch"] - t["decide"]}
        timings = {k_: v * 1000 for k_, v in timings.items()}
        timings["total"] = (time.perf_counter() - t["start"]) * 1000
        res = QueryResult(chunks, dict(denied), epoch, timings, rid,
                          [(h.chunk_id, h.doc_id, decisions[i]) for i, (h, _, _) in enumerate(hints)],
                          len(hints) - len(todo) if self.s.decision_cache else 0,
                          len(todo) if self.s.decision_cache else 0)
        if record:
            self._audit(rid, subject, res, epoch)
        return res
