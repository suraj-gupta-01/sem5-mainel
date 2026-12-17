"""FastAPI application exposing the integrity layer (system P).

Production surface: /health /query /ingest /documents /policy/* /quarantine* /reconcile
Dev/demo surface (only when dev=True): /dev/* — unauthenticated, NEVER enable in production.
"""
from __future__ import annotations

import json
import os
import time
from typing import Callable, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from . import obs
from . import review as review_mod
from .auth import verify_token
from .engine import acl_permits
from .ledger import EndorsementError, LedgerConflict, LedgerPending, LedgerUnavailable
from .models import AclEntry, AuthzUnavailable, Subject
from .parsing import ParseError, parse_bytes
from .registry import RegistryError
from .system import System


class QueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    k: Optional[int] = Field(default=None, ge=1, le=50)


class FeedbackIn(BaseModel):
    request_id: str = Field(min_length=8, max_length=64)
    rating: str = Field(pattern="^(up|down)$")
    correction: Optional[str] = Field(default=None, max_length=4000)
    question: Optional[str] = Field(default=None, max_length=2000)   # shared with the tenant admin


class ReviewIn(BaseModel):
    accept: bool
    question: Optional[str] = Field(default=None, max_length=2000)
    expected_doc: Optional[str] = Field(default=None, max_length=128)
    expected_section: str = Field(default="", max_length=64)
    reference: Optional[str] = Field(default=None, max_length=4000)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    k: Optional[int] = Field(default=None, ge=1, le=20)
    stream: bool = False
    filters: Optional[dict[str, str]] = None      # {"doc_type": "sop", "equipment": "HP-400"} (L4.4)


MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class IngestIn(BaseModel):
    doc_id: str
    text: str = Field(min_length=1)
    declared_tenant: Optional[str] = None


class AclIn(BaseModel):
    doc_id: str
    principal_type: str
    principal_id: str


class ReassignIn(BaseModel):
    doc_id: str
    new_owner: str
    acl: list[AclIn]


class Holder:
    """Mutable reference so /dev/reset can swap the whole system."""

    def __init__(self, sys_: System, factory: Optional[Callable[[], System]] = None):
        self.sys, self.factory = sys_, factory


def create_app(sys_: System, *, dev_tokens: bool = False, dev: Optional[bool] = None,
               factory: Optional[Callable[[], System]] = None,
               cors_origins: Optional[list[str]] = None) -> FastAPI:
    dev = dev_tokens if dev is None else dev
    app = FastAPI(title="Authorization-Integrity Layer for Multi-Tenant RAG", version="0.2.0")
    h = Holder(sys_, factory)
    app.state.holder = h
    origins = cors_origins or os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"],
                       allow_headers=["Authorization", "Content-Type"])

    @app.middleware("http")
    async def metrics_mw(request, call_next):
        t = time.perf_counter()
        response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", "unmatched")    # template, not raw path
        obs.REQUESTS.labels(route, str(response.status_code)).inc()
        obs.LATENCY.labels(route).observe(time.perf_counter() - t)
        return response

    def subject(authorization: str = Header(default="")) -> Subject:
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "missing bearer token")
        uid = verify_token(authorization[7:], h.sys.settings.token_key)
        s = h.sys.registry.get_subject(uid) if uid else None
        if s is None:
            raise HTTPException(401, "invalid token")
        return s

    def require_admin_for(s: Subject, doc_id: str) -> None:
        if s.role == "platform_admin":
            return
        try:
            rec = h.sys.registry.get_policies([doc_id]).get(doc_id)
        except RegistryError:
            raise HTTPException(503, "AUTHZ_UNAVAILABLE")
        if rec is None:
            raise HTTPException(404, "unknown document")
        if not (s.role == "admin" and s.tenant_id == rec.owner_tenant):
            raise HTTPException(403, "not an admin of the owning tenant")

    def policy_call(fn, *args):
        try:
            return fn(*args)
        except LedgerPending as e:
            # PRD rule 4: access-granting changes wait for the ledger; the caller is told it is queued.
            raise HTTPException(202, f"queued: {e}")
        except EndorsementError as e:
            raise HTTPException(422, f"ledger endorsement: {e}")
        except LedgerConflict as e:
            raise HTTPException(409, f"ledger conflict: {e}; document quarantined for review")
        except KeyError:
            raise HTTPException(404, "unknown document")
        except ValueError as e:
            raise HTTPException(422, str(e))

    def require_platform(s: Subject) -> None:
        if s.role != "platform_admin":
            raise HTTPException(403, "platform admin only")

    @app.exception_handler(AuthzUnavailable)
    async def _authz_unavailable(_req, _exc):
        return JSONResponse(status_code=503, content={"error": "AUTHZ_UNAVAILABLE", "chunks": []})

    @app.get("/me")
    def me(s: Subject = Depends(subject)):
        return s.__dict__

    @app.post("/query")
    def query(body: QueryIn, s: Subject = Depends(subject)):
        r = h.sys.gateway.query(s, body.query, body.k)
        return {"request_id": r.request_id, "epoch": r.epoch, "denied": r.denied,
                "timings_ms": r.timings_ms,
                "chunks": [{"chunk_id": c.chunk_id, "doc_id": c.doc_id, "text": c.text, "score": c.score}
                           for c in r.chunks]}

    @app.post("/v1/ask")
    def ask(body: AskIn, s: Subject = Depends(subject)):
        """Answer with citations, or refuse (PRD L1.1). stream=true -> text/event-stream (L1.6)."""
        if not body.stream:
            return h.sys.answerer.ask(s, body.question, body.k, body.filters).__dict__
        events = h.sys.answerer.ask_stream(s, body.question, body.k, body.filters)   # authorizes before streaming
        return StreamingResponse((f"event: {e['event']}\ndata: {json.dumps(e)}\n\n" for e in events),
                                 media_type="text/event-stream")

    @app.post("/v1/ingest")
    async def ingest_file(doc_id: str = Form(...), revision: Optional[str] = Form(default=None),
                          file: UploadFile = File(...), s: Subject = Depends(subject)):
        """Upload PDF, DOCX, XLSX, TXT or Markdown (L2.1). Owner comes from the registry (L2.7)."""
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "file too large")
        try:
            doc = parse_bytes(data, file.filename or "")
        except ParseError as e:
            raise HTTPException(422, str(e))
        r = h.sys.ingestor.ingest_parsed(doc_id, doc, uploader=s, revision=revision)
        code = {"indexed": 200, "quarantined": 202, "duplicate": 409}.get(r.status, 422)
        return JSONResponse(status_code=code, content={**r.__dict__, "title": doc.title, "ocr": doc.ocr,
                                                       "review_pages": doc.review_pages})

    @app.post("/ingest")
    def ingest(body: IngestIn, s: Subject = Depends(subject)):
        r = h.sys.ingestor.ingest(body.doc_id, body.text, body.declared_tenant, uploader=s)
        code = 200 if r.status == "indexed" else 202 if r.status == "quarantined" else 422
        return JSONResponse(status_code=code, content=r.__dict__)

    def readable(s: Subject, doc_id: str) -> None:
        """Document-level read check from the registry (never the index). 404, not 403, so a caller
        cannot probe which document ids exist in other tenants."""
        try:
            rec = h.sys.registry.get_policies([doc_id]).get(doc_id)
        except RegistryError:
            raise HTTPException(503, "AUTHZ_UNAVAILABLE")
        if rec is None or rec.status != "active" or not acl_permits(s, rec.acl):
            raise HTTPException(404, "not found")

    @app.get("/v1/documents/{doc_id}/revisions")
    def revisions(doc_id: str, s: Subject = Depends(subject)):
        """Revision history (L5.1); only the newest revision is retrievable by /v1/ask (L5.2)."""
        readable(s, doc_id)
        return {"doc_id": doc_id, "revisions": h.sys.content.revisions(doc_id)}

    @app.get("/v1/documents/{doc_id}/revisions/{revision}")
    def revision(doc_id: str, revision: str, s: Subject = Depends(subject)):
        """An older revision, on explicit request (L5.2), marked as superseded when it is."""
        readable(s, doc_id)
        row = h.sys.content.revision_row(doc_id, revision)
        if row is None:
            raise HTTPException(404, "not found")
        return {**row, "superseded": row["superseded_by"] is not None,
                "chunks": h.sys.content.revision_chunks(doc_id, revision)}

    @app.get("/v1/sources/{chunk_id}")
    def source(chunk_id: str, s: Subject = Depends(subject)):
        """Source view for a citation (L5.3): the chunk with its neighbours, after a registry check."""
        meta = h.sys.content.citations([chunk_id]).get(chunk_id)
        if meta is None:
            raise HTTPException(404, "not found")
        readable(s, meta["doc_id"])
        ids = h.sys.content.chunk_ids_for(meta["doc_id"])
        i = ids.index(chunk_id)
        around = ids[max(0, i - 1): i + 2]
        texts = h.sys.content.get_texts(around)
        return {**meta, "text": texts[chunk_id],
                "context": [{"chunk_id": c, "text": texts[c]} for c in around]}

    @app.get("/documents")
    def documents(s: Subject = Depends(subject)):
        """Admins see their tenant's documents; platform admins see all. Others: 403."""
        if s.role not in ("admin", "platform_admin"):
            raise HTTPException(403, "admin only")
        try:
            docs = h.sys.registry.list_documents()
        except RegistryError:
            raise HTTPException(503, "AUTHZ_UNAVAILABLE")
        if s.role == "admin":
            docs = [d for d in docs if d.owner_tenant == s.tenant_id]
        return {"documents": [{"doc_id": d.doc_id, "owner_tenant": d.owner_tenant,
                               "classification": d.classification, "policy_version": d.policy_version,
                               "status": d.status,
                               "acl": [{"principal_type": e.principal_type, "principal_id": e.principal_id}
                                       for e in d.acl]} for d in sorted(docs, key=lambda x: x.doc_id)]}

    @app.get("/v1/ledger/verify/{doc_id}")
    def ledger_verify(doc_id: str, s: Subject = Depends(subject)):
        """Ledger history and whether registry, content hash and ACL hash agree (PRD section 7).
        Readers of the document, the owner's admin and the platform may verify; others get 404."""
        if h.sys.ledger is None:
            raise HTTPException(404, "no ledger configured")
        if s.role != "platform_admin":
            try:
                rec = h.sys.registry.get_policies([doc_id]).get(doc_id)
            except RegistryError:
                raise HTTPException(503, "AUTHZ_UNAVAILABLE")
            owner_admin = rec is not None and s.role == "admin" and s.tenant_id == rec.owner_tenant
            if not owner_admin:
                readable(s, doc_id)
        try:
            return h.sys.ledger.verify(doc_id)
        except LedgerUnavailable:
            raise HTTPException(503, "LEDGER_UNAVAILABLE")

    @app.get("/v1/ledger/root/{day}")
    def ledger_root(day: str, s: Subject = Depends(subject)):
        """Daily Merkle root of the hash-chain ledger, for publishing outside the platform."""
        root = getattr(h.sys.ledger.ledger, "merkle_root", None) if h.sys.ledger else None
        if root is None:
            raise HTTPException(404, "no hash-chain ledger")
        return {"day": day, "merkle_root": root(day)}

    @app.post("/v1/index/rebuild")
    def index_rebuild(s: Subject = Depends(subject)):
        """Build a fresh index from the trusted stores and swap the serving alias to it (L3.4)."""
        require_platform(s)
        from .bluegreen import rebuild_and_swap
        return rebuild_and_swap(h.sys)

    @app.post("/v1/index/rollback")
    def index_rollback(s: Subject = Depends(subject)):
        require_platform(s)
        from .bluegreen import rollback
        return rollback(h.sys)

    @app.post("/v1/ledger/reconcile")
    def ledger_reconcile(s: Subject = Depends(subject)):
        require_platform(s)
        if h.sys.ledger_reconciler is None:
            raise HTTPException(404, "no ledger configured")
        return h.sys.ledger_reconciler.run()

    @app.post("/v1/policy/grant")
    @app.post("/policy/grant")
    def grant(body: AclIn, s: Subject = Depends(subject)):
        require_admin_for(s, body.doc_id)
        return {"epoch": policy_call(h.sys.policy.grant, body.doc_id, AclEntry(body.principal_type, body.principal_id))}

    @app.post("/v1/policy/revoke")
    @app.post("/policy/revoke")
    def revoke(body: AclIn, s: Subject = Depends(subject)):
        require_admin_for(s, body.doc_id)
        return {"epoch": policy_call(h.sys.policy.revoke, body.doc_id, AclEntry(body.principal_type, body.principal_id))}

    @app.post("/v1/policy/reassign")
    @app.post("/policy/reassign")
    def reassign(body: ReassignIn, s: Subject = Depends(subject)):
        require_platform(s)
        acl = [AclEntry(a.principal_type, a.principal_id) for a in body.acl]
        return {"epoch": policy_call(h.sys.policy.reassign, body.doc_id, body.new_owner, acl)}

    @app.get("/quarantine")
    def quarantine(s: Subject = Depends(subject)):
        require_platform(s)
        return {"open": h.sys.registry.open_quarantine()}

    @app.post("/quarantine/{doc_id}/recover")
    def recover(doc_id: str, s: Subject = Depends(subject)):
        require_platform(s)
        return {"doc_id": doc_id, "outcome": h.sys.quarantine.recover(doc_id)}

    @app.post("/reconcile")
    def reconcile(s: Subject = Depends(subject)):
        require_platform(s)
        try:
            rep = h.sys.reconciler.run()
        except RegistryError:
            raise HTTPException(503, "AUTHZ_UNAVAILABLE")
        return rep.__dict__

    @app.get("/metrics")
    def metrics():
        """Prometheus scrape endpoint (L7.3). Counts, latencies and versions only; never text."""
        h.sys.answerer.observer.refresh_gauges()
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/v1/feedback")
    def feedback(body: FeedbackIn, s: Subject = Depends(subject)):
        """Thumbs and corrections for the caller's own answers; they feed a review queue (L8.5)."""
        own = h.sys.db.query("SELECT 1 FROM audit_events WHERE kind = 'answer' AND "
                             "json_extract(payload, '$.request_id') = ? AND json_extract(payload, '$.user_id') = ?",
                             (body.request_id, s.user_id))
        if not own:
            raise HTTPException(404, "unknown request")
        h.sys.db.execute("INSERT INTO feedback (request_id, user_id, rating, correction, question, created_at)"
                         " VALUES (?, ?, ?, ?, ?, ?)", (body.request_id, s.user_id, body.rating, body.correction,
                                                       body.question, time.time()))
        obs.FEEDBACK.labels(body.rating).inc()
        return {"ok": True}

    def require_tenant_admin(s: Subject) -> None:
        if s.role != "admin":                       # tenant text stays inside the tenant: not the platform
            raise HTTPException(403, "tenant admin only")

    @app.get("/v1/feedback/queue")
    def feedback_queue(s: Subject = Depends(subject)):
        """Open feedback from the admin's own tenant (L8.5)."""
        require_tenant_admin(s)
        return {"items": review_mod.queue(h.sys.db, s)}

    @app.post("/v1/feedback/{feedback_id}/review")
    def feedback_review(feedback_id: int, body: ReviewIn, s: Subject = Depends(subject)):
        """Accept (becomes a golden question for the tenant) or reject a feedback item."""
        require_tenant_admin(s)
        try:
            return review_mod.review(h.sys.db, h.sys.registry, s, feedback_id, body.accept, body.question,
                                     body.expected_doc, body.expected_section, body.reference)
        except KeyError:
            raise HTTPException(404, "unknown feedback")
        except review_mod.ReviewError as e:
            raise HTTPException(422, str(e))

    @app.get("/v1/golden/candidates")
    def golden_candidates(s: Subject = Depends(subject)):
        """Accepted items in golden-set format (eval/golden_*.jsonl lines) for the admin's tenant."""
        require_tenant_admin(s)
        return {"items": review_mod.export(h.sys.db, s.tenant_id)}

    @app.get("/health")
    def health():
        try:
            ep = h.sys.registry.get_epoch()
            return {"status": "ok", "epoch": ep}
        except RegistryError as e:
            return JSONResponse(status_code=503, content={"status": "failing_closed", "why": str(e)})

    if dev:
        from .devtools import mount_dev
        mount_dev(app, h)

    return app


def _seeded() -> System:
    """The demo world. It anchors to a hash-chain ledger by default, so the console can show the ledger
    step; AUTHZ_RAG_LEDGER=none|fabric overrides it (fabric expects the gateway on AUTHZ_RAG_LEDGER_URL)."""
    from .config import Settings
    from .demo import seed
    from .system import build_system
    st = Settings(ledger=os.environ.get("AUTHZ_RAG_LEDGER", "hashchain"))
    if os.environ.get("AUTHZ_RAG_LEDGER_URL"):
        st.ledger_url = os.environ["AUTHZ_RAG_LEDGER_URL"]
    s = build_system(st)
    seed(s)
    if s.ledger is not None:
        s.ledger.backfill()
    return s


def dev_app() -> FastAPI:
    """`uvicorn authz_rag.api:dev_app --factory` : in-memory demo with seeded corpus + /dev endpoints."""
    return create_app(_seeded(), dev=True, factory=_seeded)


def app_from_env() -> FastAPI:
    """`uvicorn authz_rag.api:app_from_env --factory` for containers: Settings from AUTHZ_RAG_* variables,
    traces exported when AUTHZ_RAG_OTLP_ENDPOINT is set, demo data only when AUTHZ_RAG_SEED=demo."""
    import logging
    from .config import settings_from_env
    from .system import build_system
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    s = settings_from_env()
    obs.setup_tracing(otlp_endpoint=s.otlp_endpoint or None)
    sys_ = build_system(s)
    if os.environ.get("AUTHZ_RAG_SEED") == "demo" and not sys_.registry.list_documents():
        from .demo import seed
        from .prd_corpus import seed_prd
        seed(sys_, everywhere=False)
        seed_prd(sys_)
        if sys_.ledger is not None:
            try:
                sys_.ledger.backfill()
            except Exception as e:                 # ledger may be down; the reconciler anchors later
                logging.getLogger(__name__).warning("ledger backfill deferred: %s", type(e).__name__)
    return create_app(sys_, dev=s.env == "dev")
