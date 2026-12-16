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

    def put_chunks(self, doc_id: str, chunks: list[tuple], revision_id: str = "r1") -> None:
        """chunks: (chunk_id, seq, text) or (chunk_id, seq, text, section, page)."""
        rows = [(*c, "", None)[:5] for c in chunks]
        with self.db.tx() as c:
            c.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            c.executemany("INSERT INTO chunks (chunk_id, doc_id, seq, text, revision_id, section, page)"
                          " VALUES (?, ?, ?, ?, ?, ?, ?)",
                          [(cid, doc_id, seq, text, revision_id, sec or "", page)
                           for cid, seq, text, sec, page in rows])

    def put_meta(self, doc_id: str, title: str, revision: Optional[str], ocr: bool = False,
                 ocr_confidence: Optional[float] = None, review_pages: Iterable[int] = ()) -> None:
        self.db.execute("INSERT OR REPLACE INTO doc_meta VALUES (?, ?, ?, ?, ?, ?)",
                        (doc_id, title, revision, int(ocr), ocr_confidence, json.dumps(list(review_pages))))

    def embedding_inputs(self, chunk_ids: Iterable[str]) -> dict[str, str]:
        """chunk_id -> context header + text, the string that is embedded (L3.2)."""
        from .chunking import context_header
        ids = list(dict.fromkeys(chunk_ids))
        if not ids:
            return {}
        ph = ",".join("?" * len(ids))
        rows = self.db.query("SELECT c.chunk_id, c.text, c.section, m.title, m.revision FROM chunks c"
                             f" LEFT JOIN doc_meta m ON m.doc_id = c.doc_id WHERE c.chunk_id IN ({ph})", ids)
        return {r["chunk_id"]: (context_header(r["title"], r["section"], r["revision"]) + "\n" + r["text"]
                                if r["title"] else r["text"]) for r in rows}

    def citations(self, chunk_ids: Iterable[str]) -> dict[str, dict]:
        """chunk_id -> citation fields from the trusted store (never from the index payload)."""
        ids = list(dict.fromkeys(chunk_ids))
        if not ids:
            return {}
        ph = ",".join("?" * len(ids))
        rows = self.db.query("SELECT c.chunk_id, c.doc_id, c.section, c.page, m.title, m.revision FROM chunks c"
                             f" LEFT JOIN doc_meta m ON m.doc_id = c.doc_id WHERE c.chunk_id IN ({ph})", ids)
        return {r["chunk_id"]: {"chunk_id": r["chunk_id"], "doc_id": r["doc_id"], "title": r["title"] or r["doc_id"],
                                "revision": r["revision"], "section": r["section"], "page": r["page"]}
                for r in rows}

    def corpus(self) -> list[tuple[str, str]]:
        return [(r[0], r[1]) for r in self.db.query("SELECT chunk_id, text FROM chunks")]

    def get_kv(self, key: str) -> Optional[str]:
        r = self.db.query("SELECT value FROM kv WHERE key = ?", (key,))
        return r[0][0] if r else None

    def set_kv(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, value))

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
