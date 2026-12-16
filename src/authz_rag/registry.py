"""Trusted Policy Registry (C1): the only authority for access decisions.

Every change to ownership or ACLs bumps the document's ``policy_version`` and the
global monotonic ``policy_epoch`` in the same transaction.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Iterable, Optional

from .db import Database
from .models import AclEntry, PolicyRecord, Subject

VALID_PRINCIPALS = {"tenant", "department", "role", "user"}
VALID_STATUS = {"active", "quarantined", "retired"}


class RegistryError(Exception):
    """Registry unavailable, timed out, or returned an invalid result."""


@dataclass
class RegistryFault:
    """Fault hook used by experiments (F5). mode: none|down|timeout|error|malformed|empty."""
    mode: str = "none"
    latency_ms: float = 0.0
    timeout_ms: float = 200.0


class PolicyRegistry:
    def __init__(self, db: Database):
        self.db = db
        self.fault = RegistryFault()

    # ---------------------------------------------------------------- faults
    def _apply_fault(self) -> Optional[str]:
        f = self.fault
        if f.latency_ms:
            time.sleep(f.latency_ms / 1000)
        if f.mode == "down":
            raise RegistryError("registry unreachable")
        if f.mode == "timeout":
            time.sleep(f.timeout_ms / 1000)
            raise RegistryError("registry timeout")
        if f.mode == "error":
            raise RegistryError("registry internal error")
        return f.mode if f.mode in {"malformed", "empty"} else None

    # ------------------------------------------------------------ principals
    def add_tenant(self, tenant_id: str, name: Optional[str] = None) -> None:
        self.db.execute("INSERT OR IGNORE INTO tenants VALUES (?, ?)", (tenant_id, name or tenant_id))

    def add_subject(self, s: Subject) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO subjects VALUES (?, ?, ?, ?)",
            (s.user_id, s.tenant_id, s.department, s.role),
        )

    def get_subject(self, user_id: str) -> Optional[Subject]:
        rows = self.db.query("SELECT * FROM subjects WHERE user_id = ?", (user_id,))
        if not rows:
            return None
        r = rows[0]
        return Subject(r["user_id"], r["tenant_id"], r["role"], r["department"])

    # ------------------------------------------------------------- documents
    def _bump_epoch(self, conn) -> int:
        conn.execute("UPDATE policy_epoch SET epoch = epoch + 1 WHERE id = 1")
        return conn.execute("SELECT epoch FROM policy_epoch WHERE id = 1").fetchone()[0]

    def _log_change(self, conn, doc_id, kind, before, after, epoch) -> None:
        conn.execute(
            "INSERT INTO policy_changes (doc_id, change_type, before, after, epoch_after, changed_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (doc_id, kind, json.dumps(before), json.dumps(after), epoch, time.time()),
        )

    @staticmethod
    def _validate_acl(acl: Iterable[AclEntry]) -> list[AclEntry]:
        acl = list(acl)
        for e in acl:
            if e.principal_type not in VALID_PRINCIPALS or not e.principal_id:
                raise ValueError(f"invalid ACL entry {e}")
        return acl

    def register_document(self, doc_id: str, owner_tenant: str, classification: str,
                          acl: Iterable[AclEntry]) -> int:
        acl = self._validate_acl(acl)
        if not acl:
            raise ValueError("document must have at least one ACL entry")
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO documents (doc_id, owner_tenant, classification, policy_version, status)"
                " VALUES (?, ?, ?, 1, 'active')",
                (doc_id, owner_tenant, classification),
            )
            c.execute("INSERT INTO document_history VALUES (?, 1, ?)", (doc_id, owner_tenant))
            c.executemany(
                "INSERT INTO acl_entries (doc_id, principal_type, principal_id) VALUES (?, ?, ?)",
                [(doc_id, e.principal_type, e.principal_id) for e in acl],
            )
            epoch = self._bump_epoch(c)
            self._log_change(c, doc_id, "register", None,
                             {"owner": owner_tenant, "acl": [e.__dict__ for e in acl]}, epoch)
        return epoch

    def _next_version(self, c, doc_id: str, owner: Optional[str] = None) -> int:
        row = c.execute("SELECT policy_version, owner_tenant FROM documents WHERE doc_id = ?",
                        (doc_id,)).fetchone()
        if row is None:
            raise KeyError(doc_id)
        v = row[0] + 1
        new_owner = owner or row[1]
        c.execute("UPDATE documents SET policy_version = ?, owner_tenant = ? WHERE doc_id = ?",
                  (v, new_owner, doc_id))
        c.execute("INSERT INTO document_history VALUES (?, ?, ?)", (doc_id, v, new_owner))
        return v

    def grant(self, doc_id: str, entry: AclEntry) -> int:
        self._validate_acl([entry])
        with self.db.tx() as c:
            self._next_version(c, doc_id)
            c.execute("INSERT OR IGNORE INTO acl_entries (doc_id, principal_type, principal_id)"
                      " VALUES (?, ?, ?)", (doc_id, entry.principal_type, entry.principal_id))
            epoch = self._bump_epoch(c)
            self._log_change(c, doc_id, "grant", None, entry.__dict__, epoch)
        return epoch

    def revoke(self, doc_id: str, entry: AclEntry) -> int:
        with self.db.tx() as c:
            self._next_version(c, doc_id)
            c.execute("DELETE FROM acl_entries WHERE doc_id = ? AND principal_type = ? AND principal_id = ?",
                      (doc_id, entry.principal_type, entry.principal_id))
            epoch = self._bump_epoch(c)
            self._log_change(c, doc_id, "revoke", entry.__dict__, None, epoch)
        return epoch

    def reassign(self, doc_id: str, new_owner: str, new_acl: Iterable[AclEntry]) -> int:
        new_acl = self._validate_acl(new_acl)
        if not new_acl:
            raise ValueError("document must have at least one ACL entry")
        with self.db.tx() as c:
            before = c.execute("SELECT owner_tenant FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
            self._next_version(c, doc_id, owner=new_owner)
            c.execute("DELETE FROM acl_entries WHERE doc_id = ?", (doc_id,))
            c.executemany(
                "INSERT INTO acl_entries (doc_id, principal_type, principal_id) VALUES (?, ?, ?)",
                [(doc_id, e.principal_type, e.principal_id) for e in new_acl],
            )
            epoch = self._bump_epoch(c)
            self._log_change(c, doc_id, "reassign", {"owner": before[0] if before else None},
                             {"owner": new_owner}, epoch)
        return epoch

    def set_status(self, doc_id: str, status: str) -> int:
        if status not in VALID_STATUS:
            raise ValueError(status)
        with self.db.tx() as c:
            c.execute("UPDATE documents SET status = ? WHERE doc_id = ?", (status, doc_id))
            epoch = self._bump_epoch(c)
            self._log_change(c, doc_id, f"status:{status}", None, None, epoch)
        return epoch

    # ----------------------------------------------------------------- reads
    def get_epoch(self) -> int:
        try:
            mode = self._apply_fault()
        except RegistryError:
            raise
        if mode == "malformed":
            raise RegistryError("malformed epoch response")
        return int(self.db.query("SELECT epoch FROM policy_epoch WHERE id = 1")[0][0])

    def get_policies(self, doc_ids: Iterable[str]) -> dict[str, PolicyRecord]:
        """Batched authoritative lookup. Missing docs are absent from the result."""
        doc_ids = list(dict.fromkeys(d for d in doc_ids if d))
        mode = self._apply_fault()
        if mode == "empty" or not doc_ids:
            return {}
        ph = ",".join("?" * len(doc_ids))
        docs = self.db.query(f"SELECT * FROM documents WHERE doc_id IN ({ph})", doc_ids)
        acls = self.db.query(f"SELECT * FROM acl_entries WHERE doc_id IN ({ph})", doc_ids)
        by_doc: dict[str, list[AclEntry]] = {}
        for a in acls:
            by_doc.setdefault(a["doc_id"], []).append(AclEntry(a["principal_type"], a["principal_id"]))
        out = {}
        for d in docs:
            rec = PolicyRecord(d["doc_id"], d["owner_tenant"], d["classification"],
                               d["policy_version"], d["status"], tuple(by_doc.get(d["doc_id"], ())))
            if mode == "malformed":  # simulate a corrupted response from the service
                rec = PolicyRecord(rec.doc_id, None, rec.classification, "v?", "???", ())  # type: ignore[arg-type]
            out[d["doc_id"]] = rec
        return out

    def owners_at_versions(self, pairs: Iterable[tuple[str, int]]) -> dict[tuple[str, int], str]:
        pairs = list({(d, int(v)) for d, v in pairs if d is not None and v is not None})
        if not pairs:
            return {}
        ph = ",".join("(?, ?)" for _ in pairs)
        rows = self.db.query("SELECT doc_id, policy_version, owner_tenant FROM document_history"
                             f" WHERE (doc_id, policy_version) IN (VALUES {ph})", [x for p in pairs for x in p])
        return {(r[0], r[1]): r[2] for r in rows}

    def shared_with(self, s: Subject) -> list[str]:
        """Active docs owned by another tenant whose ACL names this subject: cross-tenant grants.
        Used only to widen the index pre-filter hint; every candidate is still re-authorized."""
        mode = self._apply_fault()
        if mode == "malformed":
            raise RegistryError("malformed shared-docs response")
        if mode == "empty":
            return []
        rows = self.db.query(
            "SELECT DISTINCT a.doc_id FROM acl_entries a JOIN documents d ON d.doc_id = a.doc_id"
            " WHERE d.owner_tenant != ? AND d.status = 'active' AND ("
            " (a.principal_type = 'user' AND a.principal_id = ?) OR (a.principal_type = 'tenant' AND a.principal_id = ?)"
            " OR (a.principal_type = 'department' AND a.principal_id = ?)"
            " OR (a.principal_type = 'role' AND a.principal_id = ?))",
            (s.tenant_id, s.user_id, s.tenant_id, f"{s.tenant_id}:{s.department}", f"{s.tenant_id}:{s.role}"))
        return [x[0] for x in rows]

    def pii_mode(self, tenant_id: str) -> str:
        r = self.db.query("SELECT pii_mode FROM tenant_policy WHERE tenant_id = ?", (tenant_id,))
        return r[0][0] if r else "mask"                     # default: mask PII (L2.6)

    def set_pii_mode(self, tenant_id: str, mode: str) -> None:
        if mode not in ("mask", "block", "off"):
            raise ValueError(mode)
        self.db.execute("INSERT OR REPLACE INTO tenant_policy VALUES (?, ?)", (tenant_id, mode))

    def list_documents(self) -> list[PolicyRecord]:
        ids = [r[0] for r in self.db.query("SELECT doc_id FROM documents")]
        return list(self.get_policies(ids).values()) if ids else []

    # ------------------------------------------------------------ quarantine
    def record_quarantine(self, doc_id: str, reason: str, observed: dict, expected: dict,
                          policy_version: Optional[int]) -> None:
        open_ = self.db.query("SELECT 1 FROM quarantine WHERE doc_id = ? AND resolved_at IS NULL", (doc_id,))
        if open_:
            return
        self.db.execute(
            "INSERT INTO quarantine (doc_id, reason, observed, expected, policy_version, detected_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (doc_id, reason, json.dumps(observed), json.dumps(expected), policy_version, time.time()),
        )

    def resolve_quarantine(self, doc_id: str, outcome: str) -> None:
        self.db.execute("UPDATE quarantine SET resolved_at = ?, outcome = ? WHERE doc_id = ? AND resolved_at IS NULL",
                        (time.time(), outcome, doc_id))

    def open_quarantine(self) -> list[dict]:
        return [dict(r) for r in self.db.query("SELECT * FROM quarantine WHERE resolved_at IS NULL")]


def validate_record(rec: PolicyRecord) -> bool:
    """Reject structurally invalid registry responses (fail closed on garbage)."""
    return (
        isinstance(rec.doc_id, str) and isinstance(rec.owner_tenant, str) and rec.owner_tenant != ""
        and isinstance(rec.policy_version, int) and rec.policy_version >= 1
        and rec.status in VALID_STATUS
        and all(isinstance(e, AclEntry) and e.principal_type in VALID_PRINCIPALS for e in rec.acl)
    )
