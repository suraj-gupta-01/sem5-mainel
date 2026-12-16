"""Ownership and provenance ledger (PRD section 7, L5.6, F7).

The registry stays the only authority for live decisions; the ledger is off the query path. It holds a
hash-only, multi-signed history of each document's ownership, ACL and content so the operator cannot
rewrite it unnoticed. Three adapters share one interface: ``anchor(event)``, ``history(doc_ref)``,
``verify(doc_ref, state)``: the hash chain below (tests, offline demo, the PRD's fallback) and Fabric
(``fabric_ledger.py``).
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import asdict, dataclass, field
from typing import Optional, Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from .db import Database
from .models import AclEntry

EVENTS = ("register", "revise", "grant", "revoke", "reassign", "retire", "quarantine", "recover")
COMMIT_FIRST = {"register", "grant", "reassign"}        # access-granting: wait for the ledger (rule 4)
STATUS_AFTER = {"register": "active", "retire": "retired", "quarantine": "quarantined", "recover": "active"}
PLATFORM = "platform"


class LedgerUnavailable(Exception):
    """The ledger could not be reached; callers queue (never block a revoke on it)."""


class EndorsementError(ValueError):
    """An event lacks a required signature or carries an invalid one."""


class LedgerConflict(ValueError):
    """The event claims to start from a state the ledger never attested (e.g. the registry was edited
    outside the ledgered path). The ledger refuses it, so a silent edit cannot be laundered by the
    next legitimate change."""


def tenant_key(t: str) -> str:
    return f"tenant:{t}"


def acl_hash(acl) -> str:
    rows = sorted([e.principal_type, e.principal_id] for e in acl)
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class LedgerEvent:
    doc_ref: str
    event: str
    owner_tenant: str
    policy_version: int
    acl_hash: str
    revision_hash: Optional[str]
    epoch: int
    ts: str
    prev_owner: Optional[str] = None
    prev_version: Optional[int] = None                 # the attested state this event transitions from
    prev_acl_hash: Optional[str] = None
    signers: tuple = field(default=())                  # ((key_id, signature hex), ...)

    def body(self) -> bytes:
        """Canonical bytes that every signer signs; signers themselves are excluded."""
        d = asdict(self)
        d.pop("signers")
        return json.dumps(d, sort_keys=True, separators=(",", ":")).encode()

    def to_json(self) -> dict:
        return {**asdict(self), "signers": [list(s) for s in self.signers]}

    @staticmethod
    def from_json(d: dict) -> "LedgerEvent":
        return LedgerEvent(**{**d, "signers": tuple(tuple(s) for s in d.get("signers", ()))})


def required_signers(ev: LedgerEvent) -> set[str]:
    """Endorsement policy (PRD rules 1-2). The Fabric chaincode implements the same table."""
    if ev.event == "reassign":
        return {tenant_key(ev.prev_owner or ""), tenant_key(ev.owner_tenant), PLATFORM}
    if ev.event in ("register", "revise", "grant"):
        return {tenant_key(ev.owner_tenant), PLATFORM}
    return {PLATFORM}                     # revoke, retire, quarantine, recover: the platform may act alone


class Keyring:
    """Ed25519 keys per endorser. Dev derives them from a seed; production keys belong to each tenant
    admin and the platform (NOT_DONE: client-side tenant signing)."""

    def __init__(self, seed: str):
        self.seed, self._priv = seed, {}

    def _key(self, key_id: str) -> Ed25519PrivateKey:
        if key_id not in self._priv:
            self._priv[key_id] = Ed25519PrivateKey.from_private_bytes(
                hashlib.sha256(f"{self.seed}|ledger|{key_id}".encode()).digest())
        return self._priv[key_id]

    def public_hex(self, key_id: str) -> str:
        return self._key(key_id).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()

    def sign(self, ev: LedgerEvent) -> LedgerEvent:
        sigs = tuple((k, self._key(k).sign(ev.body()).hex()) for k in sorted(required_signers(ev)))
        return LedgerEvent(**{**asdict(ev), "signers": sigs})


def check_endorsement(ev: LedgerEvent, public_keys: dict[str, str]) -> None:
    if ev.event not in EVENTS:
        raise EndorsementError(f"unknown event {ev.event}")
    have = {}
    for key_id, sig in ev.signers:
        pk = public_keys.get(key_id)
        if pk is None:
            raise EndorsementError(f"unknown signer {key_id}")
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(pk)).verify(bytes.fromhex(sig), ev.body())
        except (InvalidSignature, ValueError):
            raise EndorsementError(f"bad signature from {key_id}")
        have[key_id] = True
    missing = required_signers(ev) - set(have)
    if missing:
        raise EndorsementError("missing signatures: " + ",".join(sorted(missing)))


def check_transition(history: list[LedgerEvent], ev: LedgerEvent) -> None:
    """Compare-and-swap on the attested state; the Fabric chaincode implements the same rule."""
    if not history:
        if ev.event != "register":
            raise LedgerConflict("first event of a document must be register")
        return
    if ev.event == "register":
        raise LedgerConflict("document already registered")
    last = history[-1]
    if (ev.prev_version, ev.prev_acl_hash) != (last.policy_version, last.acl_hash):
        raise LedgerConflict("event does not start from the ledger's attested state")
    if ev.event == "reassign" and ev.prev_owner != last.owner_tenant:
        raise LedgerConflict("reassign prev_owner is not the attested owner")


def replay(history: list[LedgerEvent]) -> Optional[dict]:
    """The state the ledger attests to after its last event."""
    if not history:
        return None
    st = {"status": "active", "revision_hash": None}
    for ev in history:
        st.update(owner_tenant=ev.owner_tenant, policy_version=ev.policy_version, acl_hash=ev.acl_hash)
        if ev.revision_hash:
            st["revision_hash"] = ev.revision_hash
        st["status"] = STATUS_AFTER.get(ev.event, st["status"])
    return st


def compare(history: list[LedgerEvent], state: dict) -> dict:
    """Which fields of the registry/content state disagree with the ledger (empty dict = agree)."""
    led = replay(history)
    if led is None:
        return {"ledger": "no_history"}
    return {k: {"registry": state[k], "ledger": led[k]} for k in
            ("owner_tenant", "policy_version", "acl_hash", "status", "revision_hash")
            if k in state and state[k] is not None and state[k] != led[k]}


def verify_history(hist: list[LedgerEvent], public_keys: dict[str, str], state: dict) -> dict:
    """Re-check every event's endorsement and compare the attested state with the registry."""
    sigs_ok = True
    for ev in hist:
        try:
            check_endorsement(ev, public_keys)
        except EndorsementError:
            sigs_ok = False
    diff = compare(hist, state)
    return {"signatures_ok": sigs_ok, "agrees": not diff, "diff": diff, "history": [e.to_json() for e in hist]}


class LedgerAdapter(Protocol):
    name: str

    def register_key(self, key_id: str, public_hex: str) -> None: ...

    def anchor(self, ev: LedgerEvent) -> str: ...

    def history(self, doc_ref: str) -> list[LedgerEvent]: ...

    def verify(self, doc_ref: str, state: dict) -> dict: ...


class HashChainLedger:
    """Append-only hash chain in its own table, Merkle root per day (PRD's low-effort option).
    Tamper-evident but operator-run: anyone who keeps an old root can detect a rewrite."""

    name = "hashchain"
    GENESIS = "0" * 64

    def __init__(self, db: Database):
        self.db, self.down = db, False                 # ``down`` simulates an outage (F7, rule 3)
        self.db.execute("CREATE TABLE IF NOT EXISTS ledger_keys (key_id TEXT PRIMARY KEY, public_hex TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS ledger_chain (seq INTEGER PRIMARY KEY, doc_ref TEXT NOT NULL,"
                        " body TEXT NOT NULL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL, day TEXT NOT NULL)")

    def _guard(self) -> None:
        if self.down:
            raise LedgerUnavailable("hash-chain ledger is down")

    def register_key(self, key_id: str, public_hex: str) -> None:
        self.db.execute("INSERT OR IGNORE INTO ledger_keys VALUES (?, ?)", (key_id, public_hex))

    def public_keys(self) -> dict[str, str]:
        return {r[0]: r[1] for r in self.db.query("SELECT key_id, public_hex FROM ledger_keys")}

    def anchor(self, ev: LedgerEvent) -> str:
        self._guard()
        check_endorsement(ev, self.public_keys())
        check_transition(self.history(ev.doc_ref), ev)
        body = json.dumps(ev.to_json(), sort_keys=True, separators=(",", ":"))
        with self.db.tx() as c:
            last = c.execute("SELECT hash FROM ledger_chain ORDER BY seq DESC LIMIT 1").fetchone()
            prev = last[0] if last else self.GENESIS
            h = hashlib.sha256((prev + body).encode()).hexdigest()
            c.execute("INSERT INTO ledger_chain (doc_ref, body, prev_hash, hash, day) VALUES (?, ?, ?, ?, ?)",
                      (ev.doc_ref, body, prev, h, ev.ts[:10]))
        return h

    def history(self, doc_ref: str) -> list[LedgerEvent]:
        self._guard()
        return [LedgerEvent.from_json(json.loads(r[0])) for r in
                self.db.query("SELECT body FROM ledger_chain WHERE doc_ref = ? ORDER BY seq", (doc_ref,))]

    def chain_ok(self) -> bool:
        prev = self.GENESIS
        for body, p, h in self.db.query("SELECT body, prev_hash, hash FROM ledger_chain ORDER BY seq"):
            if p != prev or hashlib.sha256((p + body).encode()).hexdigest() != h:
                return False
            prev = h
        return True

    def merkle_root(self, day: str) -> Optional[str]:
        level = [bytes.fromhex(r[0]) for r in
                 self.db.query("SELECT hash FROM ledger_chain WHERE day = ? ORDER BY seq", (day,))]
        if not level:
            return None
        while len(level) > 1:
            if len(level) % 2:
                level.append(level[-1])
            level = [hashlib.sha256(level[i] + level[i + 1]).digest() for i in range(0, len(level), 2)]
        return level[0].hex()

    def verify(self, doc_ref: str, state: dict) -> dict:
        return {"chain_ok": self.chain_ok(), **verify_history(self.history(doc_ref), self.public_keys(), state)}


# --------------------------------------------------------------------------------------- service
class LedgerPending(Exception):
    """An access-granting change was queued because the ledger is down; it is not in effect yet."""


class LedgerService:
    """Builds, signs and anchors events from registry state, with the PRD's asymmetric commit."""

    def __init__(self, db: Database, registry, content, ledger: LedgerAdapter, keyring: Keyring, audit):
        self.db, self.registry, self.content, self.ledger, self.keys, self.audit = \
            db, registry, content, ledger, keyring, audit
        self.on_conflict = None                 # callback(doc_id): quarantine with Reason.LEDGER
        db.execute("CREATE TABLE IF NOT EXISTS doc_salts (doc_id TEXT PRIMARY KEY, salt TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS ledger_queue (id INTEGER PRIMARY KEY, doc_id TEXT NOT NULL,"
                   " event TEXT NOT NULL, apply TEXT, created_at REAL NOT NULL)")
        self._published: set[str] = set()

    # ----------------------------------------------------------------- identity and state
    def doc_ref(self, doc_id: str) -> str:
        r = self.db.query("SELECT salt FROM doc_salts WHERE doc_id = ?", (doc_id,))
        if r:
            salt = r[0][0]
        else:
            salt = secrets.token_hex(16)
            self.db.execute("INSERT OR IGNORE INTO doc_salts VALUES (?, ?)", (doc_id, salt))
            salt = self.db.query("SELECT salt FROM doc_salts WHERE doc_id = ?", (doc_id,))[0][0]
        return hashlib.sha256(f"{salt}|{doc_id}".encode()).hexdigest()

    def erase(self, doc_id: str) -> None:
        """DPDP erasure (rule 6): without the salt the on-chain hashes cannot be linked to the document."""
        self.db.execute("DELETE FROM doc_salts WHERE doc_id = ?", (doc_id,))

    def state(self, doc_id: str) -> Optional[dict]:
        rec = self.registry.get_policies([doc_id]).get(doc_id)
        if rec is None:
            return None
        meta = self.content.get_meta([doc_id]).get(doc_id) or {}
        return {"owner_tenant": rec.owner_tenant, "policy_version": rec.policy_version,
                "acl_hash": acl_hash(rec.acl), "status": rec.status, "revision_hash": meta.get("content_hash")}

    def _publish_keys(self, ev: LedgerEvent) -> None:
        for key_id in required_signers(ev) - self._published:
            self.ledger.register_key(key_id, self.keys.public_hex(key_id))
            self._published.add(key_id)

    def _event(self, doc_id: str, kind: str, st: dict, prev_owner: Optional[str] = None,
               pre: Optional[dict] = None) -> LedgerEvent:
        """``pre`` is the registry state the change started from; the ledger checks it (CAS)."""
        ev = LedgerEvent(self.doc_ref(doc_id), kind, st["owner_tenant"], st["policy_version"], st["acl_hash"],
                         st.get("revision_hash"), self.registry.get_epoch(),
                         time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), prev_owner,
                         pre["policy_version"] if pre else None, pre["acl_hash"] if pre else None)
        return self.keys.sign(ev)

    def _conflict(self, doc_id: str, ev: LedgerEvent, e: Exception) -> None:
        self.audit.event("ledger_conflict", {"doc_id": doc_id, "event": ev.event, "why": str(e)})
        if self.on_conflict is not None:
            self.on_conflict(doc_id)

    def _anchor(self, doc_id: str, ev: LedgerEvent) -> str:
        self._publish_keys(ev)
        tx = self.ledger.anchor(ev)
        self.audit.event("ledger_anchor", {"doc_id": doc_id, "event": ev.event, "tx": tx,
                                           "policy_version": ev.policy_version})
        return tx

    # ----------------------------------------------------------------- asymmetric commit
    def after(self, doc_id: str, kind: str, prev_owner: Optional[str] = None,
              pre: Optional[dict] = None) -> Optional[str]:
        """Access-reducing or content changes, already applied in the registry: anchor now or queue.
        ``pre`` is the state before the change (revoke); status and content events keep the ACL, so
        their starting state is the current one."""
        st = self.state(doc_id)
        if st is None:
            return None
        pre = pre or st
        evs = [self._event(doc_id, kind, st, prev_owner, pre)]
        try:
            if not self.ledger.history(evs[0].doc_ref):      # every history opens with a register
                evs.insert(0, self._event(doc_id, "register", {**st, **{k: pre[k] for k in
                                          ("policy_version", "acl_hash")}, "revision_hash": None}))
            tx = None
            for ev in evs:
                tx = self._anchor(doc_id, ev)
            return tx
        except LedgerUnavailable:
            for ev in evs:
                self._enqueue(doc_id, ev, None)
            return None
        except LedgerConflict as e:                       # the change stands in the registry (it reduces
            self._conflict(doc_id, evs[-1], e)            # access); the document is quarantined for review
            return None

    def first(self, doc_id: str, kind: str, prospective: dict, apply: dict,
              prev_owner: Optional[str] = None) -> str:
        """Access-granting changes: anchored before they take effect; queued (not applied) if the
        ledger is down. ``apply`` is the registry call to make once committed."""
        pre = None if kind == "register" else self.state(doc_id)
        ev = self._event(doc_id, kind, prospective, prev_owner, pre)
        try:
            tx = self._anchor(doc_id, ev)
        except LedgerUnavailable:
            self._enqueue(doc_id, ev, apply)
            raise LedgerPending(f"{kind} queued until the ledger is reachable")
        except LedgerConflict as e:
            self._conflict(doc_id, ev, e)
            raise                                         # access-granting change is not applied
        self._apply(apply)
        return tx

    def _enqueue(self, doc_id: str, ev: LedgerEvent, apply: Optional[dict]) -> None:
        self.db.execute("INSERT INTO ledger_queue (doc_id, event, apply, created_at) VALUES (?, ?, ?, ?)",
                        (doc_id, json.dumps(ev.to_json()), json.dumps(apply) if apply else None, time.time()))
        self.audit.event("ledger_queued", {"doc_id": doc_id, "event": ev.event})

    def _apply(self, apply: dict) -> None:
        op, a = apply["op"], apply["args"]
        acl = lambda xs: [AclEntry(*x) for x in xs]            # noqa: E731
        if op == "register":
            self.registry.register_document(a["doc_id"], a["owner"], a["classification"], acl(a["acl"]))
        elif op == "grant":
            self.registry.grant(a["doc_id"], AclEntry(*a["entry"]))
        elif op == "reassign":
            self.registry.reassign(a["doc_id"], a["owner"], acl(a["acl"]))
        else:
            raise ValueError(op)

    def pending_docs(self) -> set[str]:
        return {r[0] for r in self.db.query("SELECT doc_id FROM ledger_queue")}

    def flush(self) -> int:
        """Anchor queued events in order once the ledger is back; apply queued grants after commit.
        Raises LedgerUnavailable (leaving the rest queued, in order) if the ledger is still down."""
        done = 0
        for qid, doc_id, body, apply in self.db.query("SELECT id, doc_id, event, apply FROM ledger_queue ORDER BY id"):
            ev = LedgerEvent.from_json(json.loads(body))
            try:
                self._anchor(doc_id, ev)
            except LedgerConflict as e:                   # state moved on while queued: never apply
                self._conflict(doc_id, ev, e)
                apply = None
            if apply:
                self._apply(json.loads(apply))
            self.db.execute("DELETE FROM ledger_queue WHERE id = ?", (qid,))
            done += 1
        return done

    # ----------------------------------------------------------------- policy operations
    def register(self, doc_id: str, owner: str, classification: str, acl: list[AclEntry]) -> str:
        st = {"owner_tenant": owner, "policy_version": 1, "acl_hash": acl_hash(acl), "revision_hash": None}
        return self.first(doc_id, "register", st, {"op": "register", "args": {
            "doc_id": doc_id, "owner": owner, "classification": classification,
            "acl": [[e.principal_type, e.principal_id] for e in acl]}})

    def grant(self, doc_id: str, e: AclEntry) -> str:
        rec = self.registry.get_policies([doc_id]).get(doc_id)
        if rec is None:
            raise KeyError(doc_id)
        acl = set(rec.acl) | {e}
        st = {**self.state(doc_id), "policy_version": rec.policy_version + 1, "acl_hash": acl_hash(acl)}
        return self.first(doc_id, "grant", st,
                          {"op": "grant", "args": {"doc_id": doc_id, "entry": [e.principal_type, e.principal_id]}})

    def reassign(self, doc_id: str, owner: str, acl: list[AclEntry]) -> str:
        rec = self.registry.get_policies([doc_id]).get(doc_id)
        if rec is None:
            raise KeyError(doc_id)
        st = {**self.state(doc_id), "owner_tenant": owner, "policy_version": rec.policy_version + 1,
              "acl_hash": acl_hash(acl)}
        return self.first(doc_id, "reassign", st, {"op": "reassign", "args": {
            "doc_id": doc_id, "owner": owner, "acl": [[x.principal_type, x.principal_id] for x in acl]}},
            prev_owner=rec.owner_tenant)

    def backfill(self) -> int:
        """Genesis import: anchor a ``register`` for registry documents with no ledger history yet
        (existing deployments and seeded demo worlds)."""
        n = 0
        for rec in self.registry.list_documents():
            if not self.ledger.history(self.doc_ref(rec.doc_id)):
                self._anchor(rec.doc_id, self._event(rec.doc_id, "register", self.state(rec.doc_id)))
                n += 1
        return n

    def verify(self, doc_id: str) -> dict:
        st = self.state(doc_id)
        out = self.ledger.verify(self.doc_ref(doc_id), st or {})
        return {"doc_id": doc_id, "doc_ref": self.doc_ref(doc_id), "ledger": self.ledger.name,
                "registry": st, **out}
