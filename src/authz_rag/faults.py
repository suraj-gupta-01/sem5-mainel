"""Fault-injection primitives (F1-F5) applied identically to every system.

Higher-level seeded fault *plans* (corruption rate p, targets, timings) are built on top of
these by the evaluation harness.
"""
from __future__ import annotations

from .system import System


def ingest_everywhere(sys_: System, doc_id: str, text: str, declared_tenant: str, *,
                      bypass_validation: bool = False) -> dict:
    """Ingest the same submission into P, B1, B2 and B3.

    A mislabelled submission (declared != registry owner) models F1. Baselines trust the label;
    P validates it unless ``bypass_validation`` simulates a broken pipeline.
    """
    out = {"P": sys_.ingestor.ingest(doc_id, text, declared_tenant, bypass_validation=bypass_validation).status}
    rec = sys_.registry.get_policies([doc_id]).get(doc_id)
    v = rec.policy_version if rec else 1
    for b in (sys_.b1, sys_.b2, sys_.b3):
        b.ingest(doc_id, text, declared_tenant, v)
        out[b.name] = "indexed"
    return out


def _chunk_ids(sys_: System, doc_id: str) -> list[str]:
    return sys_.content.chunk_ids_for(doc_id)


def tamper_tenant(sys_: System, doc_id: str, new_tenant: str) -> None:
    """F2: attacker with index write access rewrites the tenant field after indexing."""
    ids = _chunk_ids(sys_, doc_id)
    for cid in ids:
        for coll in (sys_.settings.collection, sys_.b1.collection, sys_.b3.collection):
            try:
                sys_.index.set_payload(coll, cid, {"tenant_id": new_tenant})
            except Exception:
                pass
    # B2: move the doc's points into the attacker's collection
    for coll in [c for c in sys_.index.list_collections() if c.startswith("b2_")]:
        hits = [p for p in sys_.index.scroll_all(coll) if p.get("doc_id") == doc_id]
        if hits:
            sys_.index.delete_doc(coll, doc_id)
            vecs = sys_.embedder.embed([p["text"] for p in hits])
            sys_.index.upsert(sys_.b2.collection_for(new_tenant),
                              [(p["chunk_id"], v, {**p, "tenant_id": new_tenant}) for p, v in zip(hits, vecs)])


def drop_payload_fields(sys_: System, doc_id: str, keys: list[str]) -> None:
    """F4: missing authorization fields in the index."""
    for cid in _chunk_ids(sys_, doc_id):
        for coll in (sys_.settings.collection, sys_.b1.collection, sys_.b3.collection):
            try:
                sys_.index.delete_keys(coll, cid, keys)
            except Exception:
                pass


def set_registry_fault(sys_: System, mode: str, latency_ms: float = 0.0, timeout_ms: float = 50.0) -> None:
    """F5: registry down / timeout / error / malformed / empty / none."""
    sys_.registry.fault.mode = mode
    sys_.registry.fault.latency_ms = latency_ms
    sys_.registry.fault.timeout_ms = timeout_ms
