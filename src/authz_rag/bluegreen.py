"""Blue-green index builds (PRD L3.4, release strategy; runbook "bad index -> switch alias back").

A new build is filled from the trusted stores only (content store text, registry-derived signed hints),
checked, and then the serving alias moves to it in one atomic request. The previous build stays until
the next swap, so rollback is one alias switch.
"""
from __future__ import annotations

import json
import time

from .registry import RegistryError


def rebuild_and_swap(sys_, verify_queries: int = 3) -> dict:
    s, idx = sys_.settings, sys_.index
    alias = s.collection
    idx.ensure(alias)
    old = idx.alias_target(alias)
    new = f"{alias}__{int(time.time() * 1000)}"
    idx.create_physical(new)
    try:
        docs = [r for r in sys_.registry.list_documents() if r.status == "active"]
    except RegistryError as e:
        idx.drop(new)
        return {"swapped": False, "why": f"registry unavailable: {e}"}
    n = sum(sys_.quarantine.rebuild_doc(r, collection=new) for r in docs)
    expected = sum(len(sys_.content.chunk_ids_for(r.doc_id)) for r in docs)
    if idx.count(new) != expected or n != expected:
        idx.drop(new)
        return {"swapped": False, "why": f"point count {idx.count(new)} != content store {expected}"}
    idx.switch_alias(alias, new)
    # Smoke check on the live alias: owners can still retrieve their documents; otherwise roll back.
    probe = [r for r in docs][:verify_queries]
    for r in probe:
        owner = next((u for u in _subjects(sys_) if u.tenant_id == r.owner_tenant and u.role == "admin"), None)
        text = sys_.content.get_texts(sys_.content.chunk_ids_for(r.doc_id)[:1])
        if owner and text and not any(c.doc_id == r.doc_id for c in
                                      sys_.gateway.query(owner, next(iter(text.values()))[:200], k=10).chunks):
            idx.switch_alias(alias, old)
            idx.drop(new)
            return {"swapped": False, "why": f"smoke query lost {r.doc_id}; rolled back"}
    history = json.loads(sys_.content.get_kv("index_alias_history") or "[]")
    history.append({"from": old, "to": new, "at": time.time(), "build_id": sys_.ingestor.build_id()})
    sys_.content.set_kv("index_alias_history", json.dumps(history[-10:]))
    for stale in [h["from"] for h in history[:-1]]:          # keep only the current and previous builds
        if stale and stale != old and sys_.index.client.collection_exists(stale):
            idx.drop(stale)
    sys_.audit.event("index_swap", {"from": old, "to": new, "points": expected})
    return {"swapped": True, "from": old, "to": new, "points": expected}


def rollback(sys_) -> dict:
    history = json.loads(sys_.content.get_kv("index_alias_history") or "[]")
    if not history or not sys_.index.client.collection_exists(history[-1]["from"] or ""):
        return {"rolled_back": False, "why": "no previous build"}
    last = history.pop()
    sys_.index.switch_alias(sys_.settings.collection, last["from"])
    sys_.content.set_kv("index_alias_history", json.dumps(history))
    sys_.audit.event("index_rollback", {"to": last["from"], "from": last["to"]})
    return {"rolled_back": True, "to": last["from"], "from": last["to"]}


def _subjects(sys_):
    from .demo import USERS
    return [sys_.registry.get_subject(u.user_id) or u for u in USERS]
