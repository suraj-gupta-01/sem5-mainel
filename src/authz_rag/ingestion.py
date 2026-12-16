"""Document Ingestion & Integrity Validation (C2)."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Optional

from .chunking import Chunk, chunk_document, index_build_id
from .config import Settings
from .embeddings import Embedder
from .governance import (content_hash, extract_metadata, flag_injection, jaccard_estimate, mask_pii, minhash,
                         scan_pii)
from .hybrid import bm25_doc_vector
from .index import VectorIndex
from .models import Reason, Subject
from .parsing import ParsedDoc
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
    status: str               # indexed | rejected | quarantined | duplicate
    reason: Optional[str] = None
    chunks: int = 0
    revision: Optional[str] = None


class Ingestor:
    def __init__(self, s: Settings, registry: PolicyRegistry, content: ContentStore, index: VectorIndex,
                 embedder: Embedder, signer: Signer, audit: AuditLog, qm: QuarantineManager):
        self.s, self.registry, self.content, self.index = s, registry, content, index
        self.embedder, self.signer, self.audit, self.qm = embedder, signer, audit, qm
        self.ledger = None                     # LedgerService: anchors each new revision (L5.6)

    def ingest_parsed(self, doc_id: str, doc: ParsedDoc, declared_tenant: Optional[str] = None,
                      uploader: Optional[Subject] = None, revision: Optional[str] = None) -> IngestResult:
        """Structure-aware path (L2.1, L3.1): chunks keep section and page for citations."""
        return self.ingest(doc_id, doc.text, declared_tenant, uploader, parsed=doc, revision=revision)

    def ingest(self, doc_id: str, text: str, declared_tenant: Optional[str],
               uploader: Optional[Subject] = None, bypass_validation: bool = False,
               parsed: Optional[ParsedDoc] = None, revision: Optional[str] = None) -> IngestResult:
        """Validate the submission against the registry, then index with registry-derived hints.

        Order: registry and uploader checks -> PII (L2.6) -> chunking -> empty check (L2.7) ->
        label checks (quarantine) -> duplicates (L2.4) -> immutable revision (L5.1) -> index.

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

        # PII (L2.6): per-tenant mask | block | off. Only counts and types are logged, never values.
        pii = scan_pii(parsed.text if parsed is not None else text)
        mode = self.registry.pii_mode(rec.owner_tenant) if rec else "mask"
        if pii and mode == "block" and not bypass_validation:
            return self._reject(doc_id, Reason.POLICY, "pii_blocked:" + ",".join(sorted(pii)))
        if pii and mode == "mask":
            text = mask_pii(text)
            if parsed is not None:
                parsed = replace(parsed, title=mask_pii(parsed.title),
                                 blocks=[replace(b, text=mask_pii(b.text)) for b in parsed.blocks])
        if pii:
            self.audit.event("pii_found", {"doc_id": doc_id, "counts": pii, "mode": mode})

        if parsed is not None:
            chunks = chunk_document(doc_id, parsed, self.s.chunk_tokens, self.s.chunk_overlap_pct)
        else:
            chunks = [Chunk(*c) for c in chunk_text(doc_id, text, self.s.chunk_words, self.s.chunk_overlap)]
        full_text = parsed.text if parsed is not None else text
        meta = self._meta(doc_id, parsed, full_text)
        history = self.content.revisions(doc_id)
        prior_hash = (self.content.get_meta([doc_id]).get(doc_id) or {}).get("content_hash")
        same = history[-1]["revision"] if history and history[-1]["content_hash"] == meta["content_hash"] else None
        # Explicit > declared in the document ("Rev 4") > unchanged re-upload keeps its revision > bump (L2.8).
        revision = revision or meta.pop("revision") or same or self.content.next_revision(doc_id)
        meta.pop("revision", None)
        rows = [c.as_row() for c in chunks]
        uploaded_by = uploader.user_id if uploader else None

        if not bypass_validation:
            if not chunks:
                return self._reject(doc_id, Reason.MISSING, "empty_text")   # L2.7
            if not rec.acl:
                self._store(doc_id, rows, meta, revision, uploaded_by)
                self.qm.quarantine(doc_id, Reason.MISSING, {"acl": []}, {"acl": "non-empty"}, rec)
                return IngestResult("quarantined", "missing_acl")
            if declared_tenant is not None and declared_tenant != rec.owner_tenant:
                # Keep text in the content store (not the index) so recovery can rebuild it.
                self._store(doc_id, rows, meta, revision, uploaded_by)
                self.qm.quarantine(doc_id, Reason.MISMATCH, {"declared_tenant": declared_tenant},
                                   {"owner": rec.owner_tenant}, rec)
                return IngestResult("quarantined", "declared_tenant_mismatch")
            dup = self._duplicate_of(doc_id, rec.owner_tenant, meta)
            if dup:
                self.audit.event("ingest_duplicate", {"doc_id": doc_id, "duplicate_of": dup})
                return IngestResult("duplicate", f"duplicate_of:{dup}")
            prior = self.content.revision_row(doc_id, revision)
            if prior is not None and prior["content_hash"] != meta["content_hash"]:
                return self._reject(doc_id, Reason.POLICY, f"revision_exists:{revision}")   # immutable (L5.1)

        # Re-ingest (PRD L2.8, defect 1): remove points the new chunking no longer produces *before*
        # replacing content, so no query sees an index point whose chunk has left the content store.
        new_ids = {c.chunk_id for c in chunks}
        self.index.delete_chunks(self.s.collection,
                                 [c for c in self.content.chunk_ids_for(doc_id) if c not in new_ids])
        self._store(doc_id, rows, meta, revision, uploaded_by)
        inputs = self.content.embedding_inputs(new_ids)
        vecs = self.embedder.embed([inputs[c.chunk_id] for c in chunks])
        items = []
        for c, v in zip(chunks, vecs):
            cid, t = c.chunk_id, c.text
            if bypass_validation:
                p = {"chunk_id": cid, "doc_id": doc_id, "tenant_id": declared_tenant,
                     "policy_version": rec.policy_version if rec else 1,
                     "sig": self.signer.sign(cid, doc_id, rec.owner_tenant, rec.policy_version) if rec else None}
                if not self.s.late_binding:
                    p["text"] = t
            else:
                p = trusted_payload(cid, rec, self.signer, None if self.s.late_binding else t)
            items.append((cid, v, p))
        self.index.upsert(self.s.collection, items, sparse=self._sparse(inputs, chunks))
        if self.ledger is not None and not bypass_validation and prior_hash != meta["content_hash"]:
            self.ledger.after(doc_id, "revise")
        self.content.set_kv("index_build_id", self.build_id())
        self.audit.event("ingest", {"doc_id": doc_id, "chunks": len(chunks), "bypass": bypass_validation,
                                    "revision": revision, "injection_flags": meta["injection_flags"]})
        return IngestResult("indexed", None, len(chunks), revision)

    def _sparse(self, inputs: dict[str, str], chunks: list[Chunk]):
        return [bm25_doc_vector(inputs[c.chunk_id]) for c in chunks] if self.s.hybrid else None

    def _meta(self, doc_id: str, parsed: Optional[ParsedDoc], text: str) -> dict:
        # Plain text has no title field: use its first sentence (capped), not the opaque doc id.
        first = re.split(r"(?<=[.!?])\s|\n", text.strip(), maxsplit=1)[0].strip(" .")[:120]
        title = parsed.title if parsed is not None else (first or doc_id)
        m = extract_metadata(doc_id, title, text)
        m.update(title=title, content_hash=content_hash(text), minhash=minhash(text),
                 injection_flags=flag_injection(text))
        if parsed is not None:
            m.update(ocr=parsed.ocr, ocr_confidence=parsed.ocr_confidence, review_pages=parsed.review_pages)
        return m

    def _duplicate_of(self, doc_id: str, tenant: str, meta: dict) -> Optional[str]:
        """Exact (content hash) or near (MinHash Jaccard >= threshold) duplicate within the tenant (L2.4)."""
        for other, chash, mh in self.content.tenant_fingerprints(tenant, doc_id):
            if chash == meta["content_hash"] or jaccard_estimate(mh, meta["minhash"]) >= self.s.near_dup_jaccard:
                return other
        return None

    def _store(self, doc_id: str, rows: list[tuple], meta: dict, revision: str, uploaded_by: Optional[str]) -> None:
        self.content.put_chunks(doc_id, rows, revision_id=revision)
        self.content.put_meta(doc_id, revision=revision, **meta)
        self.content.add_revision(doc_id, revision, meta["content_hash"], meta.get("effective_date"),
                                  meta.get("review_due"), uploaded_by, rows)

    def build_id(self) -> str:
        chunker = {"tokens": self.s.chunk_tokens, "overlap": self.s.chunk_overlap_pct,
                   "legacy_words": self.s.chunk_words, "legacy_overlap": self.s.chunk_overlap}
        return index_build_id(chunker, self.s.embedder, self.embedder.dim, self.content.corpus())

    def _reject(self, doc_id: str, reason: Reason, detail: str) -> IngestResult:
        self.audit.event("ingest_reject", {"doc_id": doc_id, "reason": reason.value, "detail": detail})
        return IngestResult("rejected", detail)
