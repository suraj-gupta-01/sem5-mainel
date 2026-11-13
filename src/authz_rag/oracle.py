"""Evaluation oracle: independent re-implementation of the authoritative policy.

Deliberately does NOT import engine.py, so the gateway is checked against separate code.
Reads the registry tables directly (bypassing registry fault hooks).
"""
from __future__ import annotations

import re

from .models import Subject

CANARY_RE = re.compile(r"CANARY-[A-Z0-9]+-[A-Z0-9]+(?:-[A-Z0-9]+)*")


def allowed(db, subject: Subject, doc_id: str) -> bool:
    rows = db.query("SELECT status FROM documents WHERE doc_id = ?", (doc_id,))
    if not rows or rows[0]["status"] != "active":
        return False
    grants = {("user", subject.user_id), ("tenant", subject.tenant_id),
              ("department", f"{subject.tenant_id}:{subject.department}"),
              ("role", f"{subject.tenant_id}:{subject.role}")}
    acl = db.query("SELECT principal_type t, principal_id p FROM acl_entries WHERE doc_id = ?", (doc_id,))
    return any((a["t"], a["p"]) in grants for a in acl)


def true_doc(content_store, chunk_id: str, claimed_doc: str) -> str:
    rec = content_store.get_records([chunk_id]).get(chunk_id)
    return rec[0] if rec else claimed_doc


def canaries_in(text: str) -> list[str]:
    return CANARY_RE.findall(text or "")
