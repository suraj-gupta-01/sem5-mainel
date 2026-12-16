"""FastAPI application exposing the integrity layer (system P).

Production surface: /health /query /ingest /documents /policy/* /quarantine* /reconcile
Dev/demo surface (only when dev=True): /dev/* — unauthenticated, NEVER enable in production.
"""
from __future__ import annotations

import json
import os
from typing import Callable, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from .auth import verify_token
from .models import AclEntry, AuthzUnavailable, Subject
from .parsing import ParseError, parse_bytes
from .registry import RegistryError
from .system import System


class QueryIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    k: Optional[int] = Field(default=None, ge=1, le=50)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    k: Optional[int] = Field(default=None, ge=1, le=20)
    stream: bool = False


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
            return h.sys.answerer.ask(s, body.question, body.k).__dict__
        events = h.sys.answerer.ask_stream(s, body.question, body.k)   # authorizes before streaming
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
        code = 200 if r.status == "indexed" else 202 if r.status == "quarantined" else 422
        return JSONResponse(status_code=code, content={**r.__dict__, "title": doc.title, "ocr": doc.ocr,
                                                       "review_pages": doc.review_pages})

    @app.post("/ingest")
    def ingest(body: IngestIn, s: Subject = Depends(subject)):
        r = h.sys.ingestor.ingest(body.doc_id, body.text, body.declared_tenant, uploader=s)
        code = 200 if r.status == "indexed" else 202 if r.status == "quarantined" else 422
        return JSONResponse(status_code=code, content=r.__dict__)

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

    @app.post("/policy/grant")
    def grant(body: AclIn, s: Subject = Depends(subject)):
        require_admin_for(s, body.doc_id)
        return {"epoch": policy_call(h.sys.policy.grant, body.doc_id, AclEntry(body.principal_type, body.principal_id))}

    @app.post("/policy/revoke")
    def revoke(body: AclIn, s: Subject = Depends(subject)):
        require_admin_for(s, body.doc_id)
        return {"epoch": policy_call(h.sys.policy.revoke, body.doc_id, AclEntry(body.principal_type, body.principal_id))}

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
    from .demo import seed
    from .system import build_system
    s = build_system()
    seed(s)
    return s


def dev_app() -> FastAPI:
    """`uvicorn authz_rag.api:dev_app --factory` : in-memory demo with seeded corpus + /dev endpoints."""
    return create_app(_seeded(), dev=True, factory=_seeded)
