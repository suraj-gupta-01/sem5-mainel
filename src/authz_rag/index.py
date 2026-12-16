"""Thin wrapper around Qdrant (local mode by default)."""
from __future__ import annotations

import uuid
import warnings
from typing import Any, Iterable, Optional

from qdrant_client import QdrantClient, models as qm

from .hybrid import bm25_query_vector, rrf

DENSE, SPARSE = "dense", "bm25"


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


class VectorIndex:
    def __init__(self, client: QdrantClient, dim: int):
        self.client = client
        self.dim = dim

    @classmethod
    def local(cls, location: str, dim: int) -> "VectorIndex":
        if location == ":memory:":
            client = QdrantClient(location=":memory:")
        elif location.startswith(("http://", "https://")):
            client = QdrantClient(url=location)                       # Qdrant server (staging, prod)
        else:
            client = QdrantClient(path=location)
        return cls(client, dim)

    def ensure(self, collection: str) -> None:
        """Queries and writes go through ``collection`` as an alias over a physical build collection,
        so an index rebuild can be swapped in (and rolled back) atomically (L3.4)."""
        if not self.client.collection_exists(collection):
            self.create_physical(f"{collection}__0")
            self.switch_alias(collection, f"{collection}__0")

    def create_physical(self, name: str) -> None:
        self.client.create_collection(
            name, vectors_config={DENSE: qm.VectorParams(size=self.dim, distance=qm.Distance.COSINE)},
            sparse_vectors_config={SPARSE: qm.SparseVectorParams(modifier=qm.Modifier.IDF)})
        with warnings.catch_warnings():  # local mode ignores payload indexes; server mode uses them
            warnings.simplefilter("ignore")
            self.client.create_payload_index(name, "tenant_id", qm.PayloadSchemaType.KEYWORD)
            self.client.create_payload_index(name, "doc_id", qm.PayloadSchemaType.KEYWORD)

    def alias_target(self, alias: str) -> Optional[str]:
        return next((a.collection_name for a in self.client.get_aliases().aliases if a.alias_name == alias), None)

    def switch_alias(self, alias: str, target: str) -> None:
        ops = []
        if self.alias_target(alias) is not None:
            ops.append(qm.DeleteAliasOperation(delete_alias=qm.DeleteAlias(alias_name=alias)))
        ops.append(qm.CreateAliasOperation(create_alias=qm.CreateAlias(collection_name=target, alias_name=alias)))
        self.client.update_collection_aliases(change_aliases_operations=ops)   # one atomic request

    def count(self, collection: str) -> int:
        return self.client.count(collection, exact=True).count

    def drop(self, collection: str) -> None:
        self.client.delete_collection(collection)

    def upsert(self, collection: str, items: Iterable[tuple[str, list[float], dict]],
               sparse: Optional[list[qm.SparseVector]] = None) -> None:
        self.ensure(collection)
        items = list(items)
        sparse = sparse or [None] * len(items)
        pts = [qm.PointStruct(id=point_id(cid), payload=payload,
                              vector={DENSE: vec, **({SPARSE: sp} if sp is not None else {})})
               for (cid, vec, payload), sp in zip(items, sparse)]
        if pts:
            self.client.upsert(collection, pts, wait=True)

    def search(self, collection: str, vector: list[float], limit: int,
               tenant_hint: Optional[str] = None, extra_doc_ids: Optional[list[str]] = None
               ) -> list[tuple[dict, float]]:
        if not self.client.collection_exists(collection):
            return []
        flt = self._hint_filter(tenant_hint, extra_doc_ids)
        res = self.client.query_points(collection, query=vector, using=DENSE, query_filter=flt, limit=limit,
                                       with_payload=True)
        return [(p.payload or {}, float(p.score)) for p in res.points]

    def hybrid_search(self, collection: str, vector: list[float], text: str, limit: int, rrf_k: int = 60,
                      tenant_hint: Optional[str] = None, extra_doc_ids: Optional[list[str]] = None
                      ) -> list[tuple[dict, float]]:
        """Dense + BM25, fused by RRF over point ids (L4.1). Point ids, not payload chunk ids, are the
        fusion key, because payloads are untrusted. Returns (payload, dense cosine or 0.0) in fused order."""
        if not self.client.collection_exists(collection):
            return []
        flt = self._hint_filter(tenant_hint, extra_doc_ids)
        dense = self.client.query_points(collection, query=vector, using=DENSE, query_filter=flt, limit=limit,
                                         with_payload=True).points
        sparse = self.client.query_points(collection, query=bm25_query_vector(text), using=SPARSE,
                                          query_filter=flt, limit=limit, with_payload=True).points
        fused = rrf([[str(p.id) for p in dense], [str(p.id) for p in sparse]], rrf_k)
        by_id = {str(p.id): p for p in [*sparse, *dense]}
        cos = {str(p.id): float(p.score) for p in dense}
        order = sorted(fused, key=lambda i: -fused[i])[:limit]
        return [(by_id[i].payload or {}, cos.get(i, 0.0)) for i in order]

    @staticmethod
    def _hint_filter(tenant_hint: Optional[str], extra_doc_ids: Optional[list[str]]) -> Optional[qm.Filter]:
        flt = None
        if tenant_hint is not None:
            conds = [qm.FieldCondition(key="tenant_id", match=qm.MatchValue(value=tenant_hint))]
            if extra_doc_ids:   # cross-tenant grants: own tenant OR explicitly shared docs
                conds.append(qm.FieldCondition(key="doc_id", match=qm.MatchAny(any=list(extra_doc_ids))))
            flt = qm.Filter(should=conds) if len(conds) > 1 else qm.Filter(must=conds)
        return flt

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
