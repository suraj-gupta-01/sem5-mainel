"""Content Store (chunk text, read only after ALLOW) and Audit Log (no text, ever)."""
from __future__ import annotations

import json
import time
from typing import Iterable, Optional

from .db import Database
from .models import Decision, Subject


class ContentStore:
    def __init__(self, db: Database):
        self.db = db

    def put_chunks(self, doc_id: str, chunks: list[tuple[str, int, str]], revision_id: str = "r1") -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            c.executemany("INSERT INTO chunks (chunk_id, doc_id, seq, text, revision_id) VALUES (?, ?, ?, ?, ?)",
                          [(cid, doc_id, seq, text, revision_id) for cid, seq, text in chunks])

    def get_texts(self, chunk_ids: Iterable[str]) -> dict[str, str]:
        ids = list(chunk_ids)
        if not ids:
            return {}
        ph = ",".join("?" * len(ids))
        return {r["chunk_id"]: r["text"] for r in
                self.db.query(f"SELECT chunk_id, text FROM chunks WHERE chunk_id IN ({ph})", ids)}

    def get_records(self, chunk_ids: Iterable[str]) -> dict[str, tuple[str, str]]:
        """chunk_id -> (doc_id, text). The doc binding is trusted; payloads are not."""
        ids = list(dict.fromkeys(chunk_ids))
        if not ids:
            return {}
        ph = ",".join("?" * len(ids))
        return {r["chunk_id"]: (r["doc_id"], r["text"]) for r in
                self.db.query(f"SELECT chunk_id, doc_id, text FROM chunks WHERE chunk_id IN ({ph})", ids)}

    def chunk_ids_for(self, doc_id: str) -> list[str]:
        return [r[0] for r in self.db.query("SELECT chunk_id FROM chunks WHERE doc_id = ? ORDER BY seq", (doc_id,))]


class AuditLog:
    """Records decisions and events. Deliberately has no field for chunk text."""

    def __init__(self, db: Database):
        self.db = db

    def decisions(self, rows: list[tuple]) -> None:
        if rows:
            with self.db.tx() as c:
                c.executemany(
                    "INSERT INTO audit_decisions (ts, request_id, system, user_id, tenant_id, chunk_id, doc_id,"
                    " decision, reason, epoch, detail) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)

    @staticmethod
    def row(request_id: str, system: str, subject: Subject, chunk_id: str, doc_id: Optional[str],
            d: Decision, epoch: Optional[int]) -> tuple:
        return (time.time(), request_id, system, subject.user_id, subject.tenant_id, chunk_id, doc_id,
                "ALLOW" if d.allow else "DENY", d.reason.value, epoch, d.detail[:200])

    def event(self, kind: str, payload: dict) -> None:
        self.db.execute("INSERT INTO audit_events (ts, kind, payload) VALUES (?, ?, ?)",
                        (time.time(), kind, json.dumps(payload)))

    def fetch_decisions(self, request_id: Optional[str] = None) -> list[dict]:
        if request_id:
            return [dict(r) for r in self.db.query("SELECT * FROM audit_decisions WHERE request_id = ?", (request_id,))]
        return [dict(r) for r in self.db.query("SELECT * FROM audit_decisions")]
