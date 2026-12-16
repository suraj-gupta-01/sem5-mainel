"""Document Ingestion & Integrity Validation (C2)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .config import Settings
from .embeddings import Embedder
from .index import VectorIndex
from .models import Reason, Subject
from .quarantine import QuarantineManager, trusted_payload
from .registry import PolicyRegistry, RegistryError, validate_record
from .signing import Signer
from .stores import AuditLog, ContentStore


def chunk_text(doc_id: str, text: str, size: int, overlap: int) -> list[tuple[str, int, str]]:
    words = text.split()
    if not words:
        return []
    step = max(1, size - overlap)
    out, seq = [], 0
    for start in range(0, len(words), step):
        out.append((f"{doc_id}-c{seq:03d}", seq, " ".join(words[start:start + size])))
        seq += 1
        if start + size >= len(words):
            break
    return out


@dataclass
class IngestResult:
    status: str               # indexed | rejected | quarantined
    reason: Optional[str] = None
    chunks: int = 0


class Ingestor:
    def __init__(self, s: Settings, registry: PolicyRegistry, content: ContentStore, index: VectorIndex,
                 embedder: Embedder, signer: Signer, audit: AuditLog, qm: QuarantineManager):
        self.s, self.registry, self.content, self.index = s, registry, content, index
        self.embedder, self.signer, self.audit, self.qm = embedder, signer, audit, qm

    def ingest(self, doc_id: str, text: str, declared_tenant: Optional[str],
               uploader: Optional[Subject] = None, bypass_validation: bool = False) -> IngestResult:
        """Validate the submission against the registry, then index with registry-derived hints.

        ``bypass_validation=True`` simulates a buggy/compromised pipeline (F1/F2/F4): the
        *declared* tenant is written into the payload. The signature is still produced by the
        registry key over the registry's truth, which is exactly what lets the gateway detect it.
        """
        try:
            rec = self.registry.get_policies([doc_id]).get(doc_id)
        except RegistryError:
            return IngestResult("rejected", "registry_unavailable")
        if rec is not None and not validate_record(rec):
            return IngestResult("rejected", "registry_invalid_response")

        if not bypass_validation:
            if rec is None:
                return self._reject(doc_id, Reason.MISSING, "no_registry_record")
            if rec.status != "active":
                return self._reject(doc_id, Reason.POLICY, f"status_{rec.status}")
            if uploader is not None:
                # Defect 2 / PRD L6.4 + L2.7: only the owning tenant's admin may upload. The platform
                # operator does not write tenant content; it repairs via recover() from the content store.
                if uploader.role != "admin":
                    return self._reject(doc_id, Reason.POLICY, "uploader_not_admin")
                if uploader.tenant_id != rec.owner_tenant:
                    return self._reject(doc_id, Reason.POLICY, "uploader_not_owner")
            if not rec.acl:
                self.content.put_chunks(doc_id, chunk_text(doc_id, text, self.s.chunk_words, self.s.chunk_overlap))
                self.qm.quarantine(doc_id, Reason.MISSING, {"acl": []}, {"acl": "non-empty"}, rec)
                return IngestResult("quarantined", "missing_acl")
            if declared_tenant is not None and declared_tenant != rec.owner_tenant:
                # Keep text in the content store (not the index) so recovery can rebuild it.
                self.content.put_chunks(doc_id, chunk_text(doc_id, text, self.s.chunk_words, self.s.chunk_overlap))
                self.qm.quarantine(doc_id, Reason.MISMATCH, {"declared_tenant": declared_tenant},
                                   {"owner": rec.owner_tenant}, rec)
                return IngestResult("quarantined", "declared_tenant_mismatch")

        chunks = chunk_text(doc_id, text, self.s.chunk_words, self.s.chunk_overlap)
        # Re-ingest (PRD L2.8, defect 1): remove points the new chunking no longer produces *before*
        # replacing content, so no query sees an index point whose chunk has left the content store.
        new_ids = {c[0] for c in chunks}
        self.index.delete_chunks(self.s.collection,
                                 [c for c in self.content.chunk_ids_for(doc_id) if c not in new_ids])
        self.content.put_chunks(doc_id, chunks)
        vecs = self.embedder.embed([c[2] for c in chunks])
        items = []
        for (cid, _seq, t), v in zip(chunks, vecs):
            if bypass_validation:
                p = {"chunk_id": cid, "doc_id": doc_id, "tenant_id": declared_tenant,
                     "policy_version": rec.policy_version if rec else 1,
                     "sig": self.signer.sign(cid, doc_id, rec.owner_tenant, rec.policy_version) if rec else None}
                if not self.s.late_binding:
                    p["text"] = t
            else:
                p = trusted_payload(cid, rec, self.signer, None if self.s.late_binding else t)
            items.append((cid, v, p))
        self.index.upsert(self.s.collection, items)
        self.audit.event("ingest", {"doc_id": doc_id, "chunks": len(chunks), "bypass": bypass_validation})
        return IngestResult("indexed", None, len(chunks))

    def _reject(self, doc_id: str, reason: Reason, detail: str) -> IngestResult:
        self.audit.event("ingest_reject", {"doc_id": doc_id, "reason": reason.value, "detail": detail})
        return IngestResult("rejected", detail)
