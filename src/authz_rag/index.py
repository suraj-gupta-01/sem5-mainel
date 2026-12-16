"""Thin wrapper around Qdrant (local mode by default)."""
from __future__ import annotations

import uuid
import warnings
from typing import Any, Iterable, Optional

from qdrant_client import QdrantClient, models as qm


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


class VectorIndex:
    def __init__(self, client: QdrantClient, dim: int):
        self.client = client
        self.dim = dim

    @classmethod
    def local(cls, location: str, dim: int) -> "VectorIndex":
        client = QdrantClient(location=":memory:") if location == ":memory:" else QdrantClient(path=location)
        return cls(client, dim)

    def ensure(self, collection: str) -> None:
        if not self.client.collection_exists(collection):
            self.client.create_collection(
                collection, vectors_config=qm.VectorParams(size=self.dim, distance=qm.Distance.COSINE))
            with warnings.catch_warnings():  # local mode ignores payload indexes; server mode uses them
                warnings.simplefilter("ignore")
                self.client.create_payload_index(collection, "tenant_id", qm.PayloadSchemaType.KEYWORD)
                self.client.create_payload_index(collection, "doc_id", qm.PayloadSchemaType.KEYWORD)

    def upsert(self, collection: str, items: Iterable[tuple[str, list[float], dict]]) -> None:
        self.ensure(collection)
        pts = [qm.PointStruct(id=point_id(cid), vector=vec, payload=payload) for cid, vec, payload in items]
        if pts:
            self.client.upsert(collection, pts, wait=True)

    def search(self, collection: str, vector: list[float], limit: int,
               tenant_hint: Optional[str] = None, extra_doc_ids: Optional[list[str]] = None
               ) -> list[tuple[dict, float]]:
        if not self.client.collection_exists(collection):
            return []
        flt = None
        if tenant_hint is not None:
            conds = [qm.FieldCondition(key="tenant_id", match=qm.MatchValue(value=tenant_hint))]
            if extra_doc_ids:   # cross-tenant grants: own tenant OR explicitly shared docs
                conds.append(qm.FieldCondition(key="doc_id", match=qm.MatchAny(any=list(extra_doc_ids))))
            flt = qm.Filter(should=conds) if len(conds) > 1 else qm.Filter(must=conds)
        res = self.client.query_points(collection, query=vector, query_filter=flt, limit=limit, with_payload=True)
        return [(p.payload or {}, float(p.score)) for p in res.points]

    def scroll_all(self, collection: str) -> list[dict]:
        if not self.client.collection_exists(collection):
            return []
        out, offset = [], None
        while True:
            pts, offset = self.client.scroll(collection, limit=512, offset=offset, with_payload=True)
            out.extend(p.payload or {} for p in pts)
            if offset is None:
                return out

    def set_payload(self, collection: str, chunk_id: str, payload: dict[str, Any]) -> None:
        """Overwrite selected payload keys (used by recovery AND by fault injection)."""
        self.client.set_payload(collection, payload=payload, points=[point_id(chunk_id)], wait=True)

    def delete_keys(self, collection: str, chunk_id: str, keys: list[str]) -> None:
        self.client.delete_payload(collection, keys=keys, points=[point_id(chunk_id)], wait=True)

    def delete_chunks(self, collection: str, chunk_ids: list[str]) -> None:
        if chunk_ids and self.client.collection_exists(collection):
            self.client.delete(collection, points_selector=qm.PointIdsList(points=[point_id(c) for c in chunk_ids]),
                               wait=True)

    def delete_doc(self, collection: str, doc_id: str) -> None:
        if self.client.collection_exists(collection):
            self.client.delete(collection, points_selector=qm.FilterSelector(filter=qm.Filter(
                must=[qm.FieldCondition(key="doc_id", match=qm.MatchValue(value=doc_id))])), wait=True)

    def list_collections(self) -> list[str]:
        return [c.name for c in self.client.get_collections().collections]
