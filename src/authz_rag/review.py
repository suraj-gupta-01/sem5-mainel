"""Feedback review queue (PRD L8.5): thumbs and corrections go to the asking user's tenant admin;
accepted items become golden questions for that tenant.

Tenant text (questions, corrections) is visible only inside the tenant: the platform operator reviews
nothing here. An accepted answerable item must name a document the asking user may read, so the
golden set never encodes an access the policy does not grant.
"""
from __future__ import annotations

import json
import time
from typing import Optional

from .engine import acl_permits
from .models import Subject


class ReviewError(ValueError):
    pass


def _user_tenant(db, user_id: str) -> Optional[str]:
    rows = db.query("SELECT tenant_id FROM subjects WHERE user_id = ?", (user_id,))
    return rows[0][0] if rows else None


def queue(db, admin: Subject) -> list[dict]:
    rows = db.query("SELECT f.id, f.request_id, f.user_id, f.rating, f.question, f.correction, f.created_at "
                    "FROM feedback f JOIN subjects s ON s.user_id = f.user_id "
                    "WHERE f.reviewed = 0 AND s.tenant_id = ? ORDER BY f.id", (admin.tenant_id,))
    out = []
    for r in rows:
        ans = db.query("SELECT payload FROM audit_events WHERE kind = 'answer' AND "
                       "json_extract(payload, '$.request_id') = ?", (r["request_id"],))
        p = json.loads(ans[0][0]) if ans else {}
        out.append({**dict(r), "refused": p.get("refused"), "cited": p.get("cited", []),
                    "model": p.get("model"), "prompt_version": p.get("prompt_version")})
    return out


def review(db, registry, admin: Subject, feedback_id: int, accept: bool, question: Optional[str] = None,
           expected_doc: Optional[str] = None, expected_section: str = "", reference: Optional[str] = None) -> dict:
    rows = db.query("SELECT user_id, question, correction, reviewed FROM feedback WHERE id = ?", (feedback_id,))
    if not rows or _user_tenant(db, rows[0]["user_id"]) != admin.tenant_id:
        raise KeyError(feedback_id)                                     # 404: other tenants' feedback
    fb = rows[0]
    if fb["reviewed"]:
        raise ReviewError("already reviewed")
    if not accept:
        db.execute("UPDATE feedback SET reviewed = 2 WHERE id = ?", (feedback_id,))
        return {"accepted": False}
    q = (question or fb["question"] or "").strip()
    if not q:
        raise ReviewError("an accepted item needs the question text")
    asker = registry.get_subject(fb["user_id"])
    if expected_doc is not None:
        pol = registry.get_policies([expected_doc]).get(expected_doc)
        if pol is None or not acl_permits(asker, pol.acl):
            raise ReviewError("the asking user may not read expected_doc")
    ref = reference if reference is not None else fb["correction"]
    kind = "answer" if expected_doc else "unanswerable"
    if kind == "answer" and not ref:
        raise ReviewError("an answerable item needs a reference answer")
    cur = db.execute("INSERT INTO golden_candidates (tenant_id, user_id, kind, question, expected_doc, "
                     "expected_section, reference, feedback_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (admin.tenant_id, fb["user_id"], kind, q, expected_doc, expected_section, ref, feedback_id,
                      time.time()))
    db.execute("UPDATE feedback SET reviewed = 1 WHERE id = ?", (feedback_id,))
    return {"accepted": True, "golden_id": f"fb{cur.lastrowid:04d}", "kind": kind}


def export(db, tenant_id: str) -> list[dict]:
    """Golden-set lines (same schema as eval/golden_*.jsonl) for one tenant."""
    return [{"id": f"fb{r['id']:04d}", "kind": r["kind"], "user": r["user_id"], "question": r["question"],
             "expected_doc": r["expected_doc"], "expected_section": r["expected_section"],
             "reference": r["reference"], "source": "feedback"}
            for r in db.query("SELECT * FROM golden_candidates WHERE tenant_id = ? ORDER BY id", (tenant_id,))]
