"""Shared data types."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Reason(str, Enum):
    ALLOW = "ALLOW"
    POLICY = "POLICY"            # registry ACL does not permit subject
    MISMATCH = "MISMATCH"        # index tenant hint contradicts registry owner (corruption)
    STALE = "STALE"              # hint matches an *older* registry state; needs reindex
    TAMPER = "TAMPER"            # signature over auth attributes invalid
    MISSING = "MISSING"          # no registry record / required fields absent
    QUARANTINED = "QUARANTINED"  # document isolated pending recovery
    RETIRED = "RETIRED"
    FAIL_CLOSED = "FAIL_CLOSED"  # authorization could not be established
    LEDGER = "LEDGER"            # registry state disagrees with the ownership ledger (F7)


INTEGRITY_REASONS = {Reason.MISMATCH, Reason.TAMPER, Reason.MISSING}


@dataclass(frozen=True)
class Subject:
    user_id: str
    tenant_id: str
    role: str
    department: Optional[str] = None


@dataclass(frozen=True)
class AclEntry:
    principal_type: str  # tenant | department | role | user
    principal_id: str    # tenant: "F1"; department: "F1:maintenance"; role: "F1:engineer"; user: "u123"


@dataclass(frozen=True)
class PolicyRecord:
    doc_id: str
    owner_tenant: str
    classification: str
    policy_version: int
    status: str  # active | quarantined | retired
    acl: tuple[AclEntry, ...]


@dataclass(frozen=True)
class Hint:
    """Untrusted authorization hint stored in the vector index payload."""
    chunk_id: str
    doc_id: Optional[str]
    tenant_id: Optional[str]
    policy_version: Optional[int]
    sig: Optional[str]


@dataclass(frozen=True)
class Decision:
    allow: bool
    reason: Reason
    detail: str = ""


@dataclass
class RetrievedChunk:
    chunk_id: str
    doc_id: str
    text: str
    score: float


@dataclass
class QueryResult:
    chunks: list[RetrievedChunk]
    denied: dict[str, int] = field(default_factory=dict)
    epoch: Optional[int] = None
    timings_ms: dict[str, float] = field(default_factory=dict)
    request_id: str = ""
    decisions: list = field(default_factory=list, repr=False)   # (chunk_id, doc_id, Decision) for the audit
    cache_hits: int = 0
    cache_misses: int = 0


class AuthzUnavailable(Exception):
    """Raised when authorization cannot be established; callers must release nothing."""
