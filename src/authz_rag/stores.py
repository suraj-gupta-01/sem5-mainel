"""Content Store (chunk text, read only after ALLOW) and Audit Log (no text, ever)."""
from __future__ import annotations

import json
import time
from datetime import date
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

    META_JSON = ("review_pages", "equipment", "minhash")

    def put_meta(self, doc_id: str, **fields) -> None:
        row = {k: (json.dumps(v) if k in self.META_JSON else int(v) if isinstance(v, bool) else v)
               for k, v in fields.items()}
        cols = ["doc_id", *row]
        self.db.execute(f"INSERT OR REPLACE INTO doc_meta ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        (doc_id, *row.values()))

    def get_meta(self, doc_ids: Iterable[str]) -> dict[str, dict]:
        ids = list(dict.fromkeys(doc_ids))
        if not ids:
            return {}
        rows = self.db.query(f"SELECT * FROM doc_meta WHERE doc_id IN ({','.join('?' * len(ids))})", ids)
        out = {}
        for r in rows:
            d = dict(r)
            for k in self.META_JSON:
                d[k] = json.loads(d[k]) if d[k] else None
            out[d["doc_id"]] = d
        return out

    def tenant_fingerprints(self, tenant_id: str, exclude: str) -> list[tuple[str, str, list[int]]]:
        """(doc_id, content_hash, minhash) of the tenant's other documents, for duplicate checks (L2.4)."""
        rows = self.db.query("SELECT m.doc_id, m.content_hash, m.minhash FROM doc_meta m JOIN documents d"
                             " ON d.doc_id = m.doc_id WHERE d.owner_tenant = ? AND m.doc_id != ?"
                             " AND m.content_hash IS NOT NULL", (tenant_id, exclude))
        return [(r[0], r[1], json.loads(r[2]) if r[2] else []) for r in rows]

    # ---------------------------------------------------------------- revisions (L5.1, L5.2)
    def revision_row(self, doc_id: str, revision: str) -> Optional[dict]:
        r = self.db.query("SELECT * FROM revisions WHERE doc_id = ? AND revision = ?", (doc_id, revision))
        return dict(r[0]) if r else None

    def revisions(self, doc_id: str) -> list[dict]:
        return [dict(r) for r in self.db.query("SELECT * FROM revisions WHERE doc_id = ? ORDER BY created_at",
                                               (doc_id,))]

    def next_revision(self, doc_id: str) -> str:
        nums = [int(r["revision"]) for r in self.revisions(doc_id) if str(r["revision"]).isdigit()]
        return str(max(nums) + 1) if nums else "1"

    def add_revision(self, doc_id: str, revision: str, chash: str, effective_date: Optional[str],
                     review_due: Optional[str], uploaded_by: Optional[str], rows: list[tuple]) -> None:
        """Append-only: a revision row is never rewritten except to record what superseded it."""
        with self.db.tx() as c:
            c.execute("UPDATE revisions SET superseded_by = ? WHERE doc_id = ? AND superseded_by IS NULL"
                      " AND revision != ?", (revision, doc_id, revision))
            c.execute("INSERT OR IGNORE INTO revisions VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                      (doc_id, revision, chash, effective_date, review_due, uploaded_by, time.time()))
            c.executemany("INSERT OR IGNORE INTO revision_chunks VALUES (?, ?, ?, ?, ?, ?, ?)",
                          [(doc_id, revision, cid, seq, text, sec or "", page)
                           for cid, seq, text, sec, page in [(*r, "", None)[:5] for r in rows]])

    def revision_chunks(self, doc_id: str, revision: str) -> list[dict]:
        return [dict(r) for r in self.db.query("SELECT chunk_id, seq, text, section, page FROM revision_chunks"
                                               " WHERE doc_id = ? AND revision = ? ORDER BY seq", (doc_id, revision))]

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
        rows = self.db.query("SELECT c.chunk_id, c.doc_id, c.section, c.page, m.title, m.revision, m.review_due,"
                             " m.doc_type, m.draft FROM chunks c"
                             f" LEFT JOIN doc_meta m ON m.doc_id = c.doc_id WHERE c.chunk_id IN ({ph})", ids)
        today = date.today().isoformat()
        return {r["chunk_id"]: {"chunk_id": r["chunk_id"], "doc_id": r["doc_id"], "title": r["title"] or r["doc_id"],
                                "revision": r["revision"], "section": r["section"], "page": r["page"],
                                "superseded": False, "review_due": r["review_due"],
                                "review_overdue": bool(r["review_due"]) and r["review_due"] < today,
                                "doc_type": r["doc_type"], "draft": bool(r["draft"])}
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
