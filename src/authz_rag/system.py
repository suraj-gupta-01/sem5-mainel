"""Wires all components together. One object per experiment run."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .baselines import B1SharedFilter, B2PerTenant, B3NaivePostCheck
from .config import Settings
from .db import Database
from .embeddings import Embedder, get_embedder
from .gateway import IntegrityGateway
from .index import VectorIndex
from .ingestion import Ingestor
from .llm import Generator, get_generator
from .quarantine import PolicyService, QuarantineManager, Reconciler
from .rag import Answerer
from .rerank import get_reranker
from .registry import PolicyRegistry
from .signing import Signer
from .stores import AuditLog, ContentStore


@dataclass
class System:
    settings: Settings
    db: Database
    registry: PolicyRegistry
    content: ContentStore
    audit: AuditLog
    index: VectorIndex
    embedder: Embedder
    signer: Signer
    quarantine: QuarantineManager
    ingestor: Ingestor
    gateway: IntegrityGateway
    policy: PolicyService
    reconciler: Reconciler
    b1: B1SharedFilter
    b2: B2PerTenant
    b3: B3NaivePostCheck
    answerer: Answerer

    def systems(self) -> dict:
        return {"P": self.gateway, "B1": self.b1, "B2": self.b2, "B3": self.b3}


def build_system(s: Optional[Settings] = None, *, b3_ttl_s: float = 30.0, b3_on_error: str = "deny",
                 sync_refresh: bool = True, index: Optional[VectorIndex] = None,
                 embedder: Optional[Embedder] = None, generator: Optional[Generator] = None) -> System:
    s = s or Settings()
    db = Database(s.db_path)
    registry = PolicyRegistry(db)
    content, audit = ContentStore(db), AuditLog(db)
    embedder = embedder or get_embedder(s.embedder, s.embed_dim)
    index = index or VectorIndex.local(s.qdrant_location, embedder.dim)
    signer = Signer(s.signing_seed)
    qm = QuarantineManager(s, registry, content, index, embedder, signer, audit)
    kw = dict(chunk_words=s.chunk_words, overlap=s.chunk_overlap, k=s.k)
    gateway = IntegrityGateway(s, registry, content, index, embedder, signer.verifier(), audit, qm)
    return System(
        settings=s, db=db, registry=registry, content=content, audit=audit, index=index, embedder=embedder,
        signer=signer, quarantine=qm,
        ingestor=Ingestor(s, registry, content, index, embedder, signer, audit, qm),
        gateway=gateway,
        policy=PolicyService(registry, qm, sync_refresh=sync_refresh),
        reconciler=Reconciler(s, registry, index, signer.verifier(), qm),
        b1=B1SharedFilter(index, embedder, **kw),
        b2=B2PerTenant(index, embedder, **kw),
        b3=B3NaivePostCheck(index, embedder, registry, audit, ttl_s=b3_ttl_s, on_error=b3_on_error,
                            overfetch=s.overfetch, **kw),
        answerer=Answerer(s, gateway, content, generator or get_generator(s), audit, get_reranker(s.reranker),
                          registry.pii_mode),
    )
