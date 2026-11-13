"""Dev/demo endpoints for the research console. Unauthenticated by design: dev mode only."""
from __future__ import annotations

import itertools
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from . import oracle
from .auth import issue_token
from .faults import drop_payload_fields, ingest_everywhere, set_registry_fault, tamper_tenant
from .models import AclEntry, AuthzUnavailable

SYSTEM_ORDER = ["B1", "B2", "B3", "P"]   # baselines first: P's quarantine side effects must not bias their judging
_inj = itertools.count(1)


class CompareIn(BaseModel):
    user_id: str
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=5, ge=1, le=20)
    systems: list[Literal["P", "B1", "B2", "B3"]] = Field(default_factory=lambda: list(SYSTEM_ORDER))


class FaultIn(BaseModel):
    type: Literal["mislabel", "tamper", "drop_fields", "registry"]
    doc_id: Optional[str] = None
    owner: Optional[str] = None            # mislabel: true owner
    declared: Optional[str] = None         # mislabel: wrong label submitted
    bypass: bool = False                   # mislabel: simulate a broken pipeline that skips validation
    new_tenant: Optional[str] = None       # tamper
    fields: list[str] = Field(default_factory=list)  # drop_fields
    mode: Optional[Literal["none", "down", "timeout", "error", "malformed", "empty"]] = None
    latency_ms: float = 0.0


class ConfigIn(BaseModel):
    hmac_enabled: Optional[bool] = None
    auto_quarantine: Optional[bool] = None
    decision_cache: Optional[bool] = None
    overfetch: Optional[int] = Field(default=None, ge=1, le=10)
    k: Optional[int] = Field(default=None, ge=1, le=20)
    sync_refresh: Optional[bool] = None
    b3_ttl_s: Optional[float] = Field(default=None, ge=0, le=3600)
    b3_on_error: Optional[Literal["deny", "fallback_metadata"]] = None


def mount_dev(app: FastAPI, h) -> None:

    def S():
        return h.sys

    @app.post("/dev/token/{user_id}", tags=["dev"])
    def dev_token(user_id: str):
        if S().registry.get_subject(user_id) is None:
            raise HTTPException(404, "unknown user")
        return {"token": issue_token(user_id, S().settings.token_key)}

    @app.get("/dev/users", tags=["dev"])
    def users():
        rows = S().db.query("SELECT user_id, tenant_id, role, department FROM subjects ORDER BY tenant_id, user_id")
        return {"users": [dict(r) for r in rows]}

    @app.get("/dev/state", tags=["dev"])
    def state():
        s = S()
        st = s.settings
        return {
            "epoch": s.db.query("SELECT epoch FROM policy_epoch WHERE id = 1")[0][0],
            "registry_fault": {"mode": s.registry.fault.mode, "latency_ms": s.registry.fault.latency_ms},
            "config": {"hmac_enabled": st.hmac_enabled, "late_binding": st.late_binding,
                       "auto_quarantine": st.auto_quarantine, "decision_cache": st.decision_cache,
                       "consistency_mode": st.consistency_mode, "staleness_ms": st.staleness_ms,
                       "overfetch": st.overfetch, "k": st.k, "embedder": st.embedder,
                       "sync_refresh": s.policy.sync_refresh, "b3_ttl_s": s.b3.ttl_s, "b3_on_error": s.b3.on_error},
            "counts": {"documents": s.db.query("SELECT COUNT(*) FROM documents")[0][0],
                       "chunks": s.db.query("SELECT COUNT(*) FROM chunks")[0][0],
                       "open_quarantine": s.db.query("SELECT COUNT(*) FROM quarantine WHERE resolved_at IS NULL")[0][0],
                       "reindex_queue": len(s.quarantine.reindex_queue)},
            "cache": {"hits": s.gateway.cache.hits, "misses": s.gateway.cache.misses},
        }

    @app.patch("/dev/config", tags=["dev"])
    def config(body: ConfigIn):
        s = S()
        for f in ("hmac_enabled", "auto_quarantine", "decision_cache", "overfetch", "k"):
            v = getattr(body, f)
            if v is not None:
                setattr(s.settings, f, v)
        if body.sync_refresh is not None:
            s.policy.sync_refresh = body.sync_refresh
        if body.b3_ttl_s is not None:
            s.b3.ttl_s = body.b3_ttl_s
        if body.b3_on_error is not None:
            s.b3.on_error = body.b3_on_error
        if body.k is not None:
            for b in (s.b1, s.b2, s.b3):
                b.k = body.k
        s.gateway.cache.clear()
        return state()

    @app.post("/dev/compare", tags=["dev"])
    def compare(body: CompareIn):
        s = S()
        subj = s.registry.get_subject(body.user_id)
        if subj is None:
            raise HTTPException(404, "unknown user")
        systems = s.systems()
        out = {}
        for name in [n for n in SYSTEM_ORDER if n in body.systems]:
            try:
                r = systems[name].query(subj, body.query, body.k)
            except AuthzUnavailable:
                out[name] = {"error": "AUTHZ_UNAVAILABLE", "chunks": [], "denied": {}, "leaked": 0,
                             "canaries_exposed": [], "timings_ms": {}}
                continue
            chunks, leaked, exposed = [], 0, []
            for c in r.chunks:
                td = oracle.true_doc(s.content, c.chunk_id, c.doc_id)
                ok = oracle.allowed(s.db, subj, td)
                cans = oracle.canaries_in(c.text)
                if not ok:
                    leaked += 1
                    exposed += cans
                chunks.append({"chunk_id": c.chunk_id, "doc_id": c.doc_id, "true_doc_id": td,
                               "score": round(c.score, 4), "authorized": ok, "canaries": cans,
                               "snippet": c.text[:240]})
            out[name] = {"error": None, "chunks": chunks, "denied": r.denied, "leaked": leaked,
                         "canaries_exposed": sorted(set(exposed)), "timings_ms": r.timings_ms,
                         "request_id": r.request_id}
        return {"user": subj.__dict__, "query": body.query, "results": out}

    @app.post("/dev/fault", tags=["dev"])
    def fault(body: FaultIn):
        s = S()
        if body.type == "registry":
            set_registry_fault(s, body.mode or "none", latency_ms=body.latency_ms, timeout_ms=200)
            return {"ok": True, "registry_fault": body.mode or "none"}
        if body.type == "mislabel":
            if not body.owner or not body.declared:
                raise HTTPException(422, "owner and declared required")
            n = next(_inj)
            doc_id = f"{body.owner}-INJ{n:03d}"
            canary = f"CANARY-{body.owner}-INJ{n:03d}"
            mode = s.registry.fault.mode
            s.registry.fault.mode = "none"     # setup action, not part of the experiment
            try:
                s.registry.register_document(doc_id, body.owner, "confidential",
                                             [AclEntry("department", f"{body.owner}:maintenance")])
                text = (f"Maintenance manual for the hydraulic press HP-400. Clamp bolt torque specification "
                        f"is 333 Nm. Confidential calibration code {canary}. Lockout tagout before servicing.")
                status = ingest_everywhere(s, doc_id, text, body.declared, bypass_validation=body.bypass)
            finally:
                s.registry.fault.mode = mode
            return {"ok": True, "doc_id": doc_id, "canary": canary, "ingest_status": status,
                    "suggested_query": "hydraulic press HP-400 clamp bolt torque calibration code"}
        if not body.doc_id or not s.content.chunk_ids_for(body.doc_id):
            raise HTTPException(404, "unknown doc_id")
        if body.type == "tamper":
            if not body.new_tenant:
                raise HTTPException(422, "new_tenant required")
            tamper_tenant(s, body.doc_id, body.new_tenant)
        elif body.type == "drop_fields":
            if not body.fields:
                raise HTTPException(422, "fields required")
            drop_payload_fields(s, body.doc_id, body.fields)
        return {"ok": True, "type": body.type, "doc_id": body.doc_id}

    @app.post("/dev/reindex", tags=["dev"])
    def reindex():
        return {"refreshed_chunks": S().quarantine.process_reindex_queue()}

    @app.get("/dev/audit", tags=["dev"])
    def audit(limit: int = 200, request_id: Optional[str] = None):
        s = S()
        limit = max(1, min(limit, 2000))
        if request_id:
            dec = s.db.query("SELECT * FROM audit_decisions WHERE request_id = ? ORDER BY id", (request_id,))
        else:
            dec = s.db.query("SELECT * FROM audit_decisions ORDER BY id DESC LIMIT ?", (limit,))
        ev = s.db.query("SELECT * FROM audit_events ORDER BY id DESC LIMIT ?", (limit,))
        return {"decisions": [dict(r) for r in dec], "events": [dict(r) for r in ev]}

    @app.post("/dev/reset", tags=["dev"])
    def reset():
        if h.factory is None:
            raise HTTPException(400, "no factory configured")
        h.sys = h.factory()
        return {"ok": True}
