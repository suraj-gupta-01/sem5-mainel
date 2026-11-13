"""Baselines sharing the gateway's query interface.

B1  Shared index + mandatory tenant metadata filter (text in payload).
B2  One collection per tenant; a doc goes to the collection of its *declared* tenant.
B3  Shared index + naive registry post-check: ACL looked up by doc_id with a TTL decision
    cache, no integrity checks, no epochs, no quarantine, text in payload. On registry error
    it denies (``on_error="deny"``) or, in the common fail-open variant, falls back to the
    metadata filter (``on_error="fallback_metadata"``).
"""
from __future__ import annotations

import time
import uuid
from collections import Counter
from typing import Optional

from .embeddings import Embedder
from .engine import acl_permits
from .index import VectorIndex
from .ingestion import chunk_text
from .models import AuthzUnavailable, QueryResult, Reason, RetrievedChunk, Subject
from .registry import PolicyRegistry, RegistryError
from .stores import AuditLog


class _Base:
    name = "?"

    def __init__(self, index: VectorIndex, embedder: Embedder, chunk_words: int = 120, overlap: int = 20,
                 k: int = 5):
        self.index, self.embedder = index, embedder
        self.chunk_words, self.overlap, self.k = chunk_words, overlap, k

    def collection_for(self, tenant: str) -> str:
        raise NotImplementedError

    def ingest(self, doc_id: str, text: str, declared_tenant: str, policy_version: int = 1) -> int:
        chunks = chunk_text(doc_id, text, self.chunk_words, self.overlap)
        vecs = self.embedder.embed([c[2] for c in chunks])
        self.index.upsert(self.collection_for(declared_tenant), [
            (cid, v, {"chunk_id": cid, "doc_id": doc_id, "tenant_id": declared_tenant,
                      "policy_version": policy_version, "text": t})
            for (cid, _s, t), v in zip(chunks, vecs)])
        return len(chunks)

    def _result(self, hits, k) -> QueryResult:
        return QueryResult([RetrievedChunk(p["chunk_id"], p.get("doc_id", ""), p.get("text", ""), s)
                            for p, s in hits[:k]], request_id=uuid.uuid4().hex)


class B1SharedFilter(_Base):
    name = "B1"
    collection = "b1_shared"

    def collection_for(self, tenant: str) -> str:
        return self.collection

    def query(self, subject: Subject, text: str, k: Optional[int] = None) -> QueryResult:
        k = k or self.k
        t0 = time.perf_counter()
        hits = self.index.search(self.collection, self.embedder.embed([text])[0], k, subject.tenant_id)
        r = self._result(hits, k)
        r.timings_ms = {"total": (time.perf_counter() - t0) * 1000}
        return r


class B2PerTenant(_Base):
    name = "B2"

    def collection_for(self, tenant: str) -> str:
        return f"b2_{tenant}"

    def query(self, subject: Subject, text: str, k: Optional[int] = None) -> QueryResult:
        k = k or self.k
        t0 = time.perf_counter()
        hits = self.index.search(self.collection_for(subject.tenant_id), self.embedder.embed([text])[0], k)
        r = self._result(hits, k)
        r.timings_ms = {"total": (time.perf_counter() - t0) * 1000}
        return r


class B3NaivePostCheck(_Base):
    name = "B3"
    collection = "b3_shared"

    def __init__(self, index: VectorIndex, embedder: Embedder, registry: PolicyRegistry,
                 audit: Optional[AuditLog] = None, ttl_s: float = 30.0, on_error: str = "deny",
                 overfetch: int = 3, **kw):
        super().__init__(index, embedder, **kw)
        self.registry, self.audit, self.ttl_s, self.on_error, self.overfetch = registry, audit, ttl_s, on_error, overfetch
        self._cache: dict[tuple[str, str], tuple[float, bool]] = {}

    def collection_for(self, tenant: str) -> str:
        return self.collection

    def query(self, subject: Subject, text: str, k: Optional[int] = None) -> QueryResult:
        k = k or self.k
        t0 = time.perf_counter()
        hits = self.index.search(self.collection, self.embedder.embed([text])[0], k * self.overfetch,
                                 subject.tenant_id)
        now = time.monotonic()
        need = [p["doc_id"] for p, _ in hits
                if (subject.user_id, p["doc_id"]) not in self._cache
                or now - self._cache[(subject.user_id, p["doc_id"])][0] > self.ttl_s]
        try:
            pols = self.registry.get_policies(need) if need else {}
        except RegistryError as e:
            if self.on_error == "fallback_metadata":
                r = self._result(hits, k)  # fail open to metadata filter
                r.denied = {"REGISTRY_ERROR_FALLBACK": 1}
                return r
            raise AuthzUnavailable(str(e)) from e
        for d in need:
            pol = pols.get(d)
            ok = bool(pol and isinstance(pol.acl, tuple) and acl_permits(subject, pol.acl))
            self._cache[(subject.user_id, d)] = (now, ok)
        allowed, denied = [], Counter()
        for p, s in hits:
            if self._cache[(subject.user_id, p["doc_id"])][1]:
                allowed.append((p, s))
            else:
                denied[Reason.POLICY.value] += 1
        r = self._result(allowed, k)
        r.denied = dict(denied)
        r.timings_ms = {"total": (time.perf_counter() - t0) * 1000}
        return r
