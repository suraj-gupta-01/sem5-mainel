"""Thread-safe SQLite wrapper shared by registry, content store and audit log.

In production the registry would be PostgreSQL; the SQL here is kept portable.
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS tenants (
  tenant_id TEXT PRIMARY KEY,
  name      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS subjects (
  user_id    TEXT PRIMARY KEY,
  tenant_id  TEXT NOT NULL REFERENCES tenants(tenant_id),
  department TEXT,
  role       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
  doc_id         TEXT PRIMARY KEY,
  owner_tenant   TEXT NOT NULL REFERENCES tenants(tenant_id),
  classification TEXT NOT NULL,
  policy_version INTEGER NOT NULL,
  status         TEXT NOT NULL DEFAULT 'active'
);
CREATE TABLE IF NOT EXISTS document_history (
  doc_id         TEXT NOT NULL,
  policy_version INTEGER NOT NULL,
  owner_tenant   TEXT NOT NULL,
  PRIMARY KEY (doc_id, policy_version)
);
CREATE TABLE IF NOT EXISTS acl_entries (
  doc_id         TEXT NOT NULL REFERENCES documents(doc_id),
  principal_type TEXT NOT NULL,
  principal_id   TEXT NOT NULL,
  permission     TEXT NOT NULL DEFAULT 'read',
  PRIMARY KEY (doc_id, principal_type, principal_id)
);
CREATE TABLE IF NOT EXISTS policy_epoch (
  id    INTEGER PRIMARY KEY CHECK (id = 1),
  epoch INTEGER NOT NULL
);
INSERT OR IGNORE INTO policy_epoch (id, epoch) VALUES (1, 0);
CREATE TABLE IF NOT EXISTS policy_changes (
  change_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  doc_id      TEXT,
  change_type TEXT NOT NULL,
  before      TEXT,
  after       TEXT,
  epoch_after INTEGER NOT NULL,
  changed_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS quarantine (
  q_id           INTEGER PRIMARY KEY AUTOINCREMENT,
  doc_id         TEXT NOT NULL,
  reason         TEXT NOT NULL,
  observed       TEXT,
  expected       TEXT,
  policy_version INTEGER,
  detected_at    REAL NOT NULL,
  resolved_at    REAL,
  outcome        TEXT
);
CREATE TABLE IF NOT EXISTS chunks (
  chunk_id    TEXT PRIMARY KEY,
  doc_id      TEXT NOT NULL,
  seq         INTEGER NOT NULL,
  text        TEXT NOT NULL,
  revision_id TEXT,
  section     TEXT NOT NULL DEFAULT '',
  page        INTEGER
);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE TABLE IF NOT EXISTS doc_meta (
  doc_id          TEXT PRIMARY KEY,
  title           TEXT NOT NULL,
  revision        TEXT,
  ocr             INTEGER NOT NULL DEFAULT 0,
  ocr_confidence  REAL,
  review_pages    TEXT NOT NULL DEFAULT '[]',
  doc_type        TEXT,
  draft           INTEGER NOT NULL DEFAULT 0,
  effective_date  TEXT,
  review_due      TEXT,
  owner_dept      TEXT,
  equipment       TEXT NOT NULL DEFAULT '[]',
  content_hash    TEXT,
  minhash         TEXT,
  injection_flags INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS revisions (
  doc_id         TEXT NOT NULL,
  revision       TEXT NOT NULL,
  content_hash   TEXT NOT NULL,
  effective_date TEXT,
  review_due     TEXT,
  uploaded_by    TEXT,
  created_at     REAL NOT NULL,
  superseded_by  TEXT,
  PRIMARY KEY (doc_id, revision)
);
CREATE TABLE IF NOT EXISTS revision_chunks (
  doc_id   TEXT NOT NULL,
  revision TEXT NOT NULL,
  chunk_id TEXT NOT NULL,
  seq      INTEGER NOT NULL,
  text     TEXT NOT NULL,
  section  TEXT NOT NULL DEFAULT '',
  page     INTEGER,
  PRIMARY KEY (doc_id, revision, chunk_id)
);
CREATE TABLE IF NOT EXISTS tenant_policy (
  tenant_id TEXT PRIMARY KEY,
  pii_mode  TEXT NOT NULL DEFAULT 'mask' CHECK (pii_mode IN ('mask', 'block', 'off'))
);
CREATE TABLE IF NOT EXISTS feedback (
  id          INTEGER PRIMARY KEY,
  request_id  TEXT NOT NULL,
  user_id     TEXT NOT NULL,
  rating      TEXT NOT NULL CHECK (rating IN ('up', 'down')),
  correction  TEXT,
  question    TEXT,                       -- shared by the user with their tenant admin, optional
  created_at  REAL NOT NULL,
  reviewed    INTEGER NOT NULL DEFAULT 0  -- 0 open, 1 accepted, 2 rejected
);
CREATE TABLE IF NOT EXISTS golden_candidates (
  id               INTEGER PRIMARY KEY,
  tenant_id        TEXT NOT NULL,
  user_id          TEXT NOT NULL,
  kind             TEXT NOT NULL CHECK (kind IN ('answer', 'unanswerable')),
  question         TEXT NOT NULL,
  expected_doc     TEXT,
  expected_section TEXT NOT NULL DEFAULT '',
  reference        TEXT,
  feedback_id      INTEGER NOT NULL,
  created_at       REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_decisions (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  ts         REAL NOT NULL,
  request_id TEXT,
  system     TEXT,
  user_id    TEXT,
  tenant_id  TEXT,
  chunk_id   TEXT,
  doc_id     TEXT,
  decision   TEXT NOT NULL,
  reason     TEXT NOT NULL,
  epoch      INTEGER,
  detail     TEXT
);
CREATE TABLE IF NOT EXISTS audit_events (
  id      INTEGER PRIMARY KEY AUTOINCREMENT,
  ts      REAL NOT NULL,
  kind    TEXT NOT NULL,
  payload TEXT
);
"""


class Database:
    def __init__(self, path: str = ":memory:"):
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            if path != ":memory:":
                self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        """Serialized transaction."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def query(self, sql: str, params=()):
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def execute(self, sql: str, params=()):
        with self._lock:
            return self._conn.execute(sql, params)
