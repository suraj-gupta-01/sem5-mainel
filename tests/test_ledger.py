"""Phase 3 ledger (PRD section 7, L5.6, F7) on the hash-chain adapter."""
from __future__ import annotations

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from authz_rag import Settings, build_system
from authz_rag.api import create_app
from authz_rag.auth import issue_token
from authz_rag.ledger import (EndorsementError, Keyring, LedgerConflict, LedgerEvent, LedgerPending, acl_hash,
                              check_endorsement, required_signers)
from authz_rag.models import AclEntry
from authz_rag.prd_corpus import seed_prd
from conftest import U

TQ = "What torque do I use on the HP-400 clamp bolts?"
SOP = "F1-SOP-014"


@pytest.fixture
def w():
    s = build_system(Settings(ledger="hashchain"))
    seed_prd(s)
    s.ledger.backfill()                                   # genesis import for anything not yet anchored
    assert all(s.ledger.verify(d)["agrees"] for d in ("F1-SOP-014", "F2-POL-003", "F3-SPEC-021"))
    return s


def ev(**kw):
    base = dict(doc_ref="r", event="grant", owner_tenant="F1", policy_version=2, acl_hash="a", revision_hash=None,
                epoch=1, ts="2026-12-17T00:00:00Z")
    return LedgerEvent(**{**base, **kw})


# ----------------------------------------------------------------------------- endorsement (rules 1-2)
def test_endorsement_policy_table():
    assert required_signers(ev(event="register")) == {"tenant:F1", "platform"}
    assert required_signers(ev(event="reassign", owner_tenant="F2", prev_owner="F1")) == \
        {"tenant:F1", "tenant:F2", "platform"}
    assert required_signers(ev(event="revoke")) == {"platform"}


def test_missing_or_forged_signature_is_rejected():
    k = Keyring("seed")
    keys = {kid: k.public_hex(kid) for kid in ("platform", "tenant:F1", "tenant:F2")}
    good = k.sign(ev(event="reassign", owner_tenant="F2", prev_owner="F1"))
    check_endorsement(good, keys)
    only_new = replace(good, signers=tuple(x for x in good.signers if x[0] != "tenant:F1"))
    with pytest.raises(EndorsementError, match="tenant:F1"):
        check_endorsement(only_new, keys)                 # the old owner must consent to a transfer
    with pytest.raises(EndorsementError, match="bad signature"):
        check_endorsement(replace(good, owner_tenant="F3"), keys)   # body changed after signing


# ------------------------------------------------------------------------------- what is on chain
def test_only_hashes_reach_the_ledger(w):
    rows = " ".join(r[0] for r in w.db.query("SELECT body FROM ledger_chain"))
    assert SOP not in rows and "333 Nm" not in rows and "CANARY" not in rows and "maintenance" not in rows
    v = w.ledger.verify(SOP)
    assert v["agrees"] and v["chain_ok"] and v["signatures_ok"] and len(v["doc_ref"]) == 64


def test_new_revision_is_anchored(w):
    h0 = w.ledger.verify(SOP)["history"]
    doc = w.content.revision_chunks(SOP, "4")
    text = "\n".join(c["text"] for c in doc) + "\n7. Re-torque after 50 cycles."
    assert w.ingestor.ingest(SOP, text, "F1", U["f1_admin"], revision="5").status == "indexed"
    v = w.ledger.verify(SOP)
    assert len(v["history"]) == len(h0) + 1 and v["history"][-1]["event"] == "revise" and v["agrees"]


# ------------------------------------------------------------------------- asymmetric commit (rules 3-4)
def test_grant_waits_for_ledger_and_is_applied_on_flush(w):
    w.ledger.ledger.down = True
    with pytest.raises(LedgerPending):
        w.policy.grant(SOP, AclEntry("user", "f1_op"))
    assert AclEntry("user", "f1_op") not in w.registry.get_policies([SOP])[SOP].acl   # not in effect
    assert w.answerer.ask(U["f1_op"], TQ).refused
    w.ledger.ledger.down = False
    assert w.ledger_reconciler.run()["flushed"] == 1
    assert "333 Nm" in w.answerer.ask(U["f1_op"], TQ).answer
    assert w.ledger.verify(SOP)["agrees"]


def test_revoke_never_waits_for_the_ledger(w):
    w.ledger.ledger.down = True
    w.policy.revoke(SOP, AclEntry("department", "F1:maintenance"))
    assert w.answerer.ask(U["f1_eng"], TQ).refused                 # effective immediately
    r = w.ledger_reconciler.run()
    assert r["ledger_unavailable"]
    w.ledger.ledger.down = False
    r = w.ledger_reconciler.run()
    assert r["flushed"] == 1 and not r["mismatched"] and w.ledger.verify(SOP)["agrees"]


def test_reassign_carries_both_owners_signatures(w):
    w.policy.reassign(SOP, "F2", [AclEntry("tenant", "F2")])
    last = w.ledger.verify(SOP)["history"][-1]
    assert last["event"] == "reassign" and {s[0] for s in last["signers"]} == {"tenant:F1", "tenant:F2", "platform"}


def test_api_grant_queued_is_202(w):
    c = TestClient(create_app(w))
    tok = {"Authorization": f"Bearer {issue_token('f1_admin', w.settings.token_key)}"}
    w.ledger.ledger.down = True
    r = c.post("/v1/policy/grant", json={"doc_id": SOP, "principal_type": "user", "principal_id": "f1_op"},
               headers=tok)
    assert r.status_code == 202 and "queued" in r.json()["detail"]


# ------------------------------------------------------------------------------- F7 reconciler (rule 5)
def test_operator_rewrites_registry_and_reconciler_quarantines(w):
    # The operator silently widens the ACL in the database, bypassing PolicyService and the ledger.
    w.db.execute("INSERT INTO acl_entries (doc_id, principal_type, principal_id) VALUES (?, 'tenant', 'F2')", (SOP,))
    assert "333 Nm" in w.answerer.ask(U["f2_eng"], TQ).answer        # the registry is the authority...
    r = w.ledger_reconciler.run()
    assert r["mismatched"] == [SOP]                                    # ...but the ledger catches it
    assert w.registry.get_policies([SOP])[SOP].status == "quarantined"
    assert w.answerer.ask(U["f2_eng"], TQ).refused and w.answerer.ask(U["f1_eng"], TQ).refused
    q = [x for x in w.registry.open_quarantine() if x["doc_id"] == SOP][0]
    assert q["reason"] == "LEDGER" and "acl_hash" in json.loads(q["observed"])
    assert w.quarantine.recover(SOP) == "blocked_ledger_mismatch"     # recovery cannot launder it
    w.db.execute("DELETE FROM acl_entries WHERE doc_id = ? AND principal_id = 'F2'", (SOP,))
    assert w.quarantine.recover(SOP) == "restored"
    assert "333 Nm" in w.answerer.ask(U["f1_eng"], TQ).answer and w.ledger.verify(SOP)["agrees"]


def test_content_swap_detected_by_revision_hash(w):
    w.db.execute("UPDATE doc_meta SET content_hash = 'f00d' WHERE doc_id = ?", (SOP,))
    assert w.ledger_reconciler.run()["mismatched"] == [SOP]


def test_rewriting_chain_history_breaks_the_chain(w):
    seq, body = w.db.query("SELECT seq, body FROM ledger_chain ORDER BY seq LIMIT 1")[0]
    d = json.loads(body)
    d["owner_tenant"] = "F9"
    w.db.execute("UPDATE ledger_chain SET body = ? WHERE seq = ?", (json.dumps(d), seq))
    assert not w.ledger.ledger.chain_ok()
    root = w.ledger.ledger.merkle_root(d["ts"][:10])
    assert root and len(root) == 64


def test_gateway_quarantine_and_recover_are_anchored(w):
    from authz_rag.faults import tamper_tenant
    tamper_tenant(w, SOP, "F2")
    w.gateway.query(U["f2_eng"], TQ)
    events = [e["event"] for e in w.ledger.verify(SOP)["history"]]
    assert "quarantine" in events
    assert w.quarantine.recover(SOP) == "restored"
    assert w.ledger.verify(SOP)["history"][-1]["event"] == "recover" and w.ledger.verify(SOP)["agrees"]


# ------------------------------------------------------------------------------------ erasure (rule 6)
def test_erasure_unlinks_on_chain_hashes(w):
    ref = w.ledger.doc_ref(SOP)
    w.ledger.erase(SOP)
    assert w.ledger.doc_ref(SOP) != ref                                # new salt: old history unreachable


# ------------------------------------------------------------------------------------------- API
def test_verify_endpoint_access(w):
    c = TestClient(create_app(w))
    tok = lambda u: {"Authorization": f"Bearer {issue_token(u, w.settings.token_key)}"}   # noqa: E731
    r = c.get(f"/v1/ledger/verify/{SOP}", headers=tok("f1_eng"))
    assert r.status_code == 200 and r.json()["agrees"] and r.json()["ledger"] == "hashchain"
    assert c.get(f"/v1/ledger/verify/{SOP}", headers=tok("f1_admin")).status_code == 200
    assert c.get(f"/v1/ledger/verify/{SOP}", headers=tok("f2_eng")).status_code == 404
    assert c.get(f"/v1/ledger/verify/{SOP}", headers=tok("platform")).status_code == 200
    assert c.post("/v1/ledger/reconcile", headers=tok("f1_admin")).status_code == 403
    assert c.post("/v1/ledger/reconcile", headers=tok("platform")).json()["mismatched"] == []


def test_acl_hash_is_order_independent():
    a, b = AclEntry("tenant", "F1"), AclEntry("role", "F1:admin")
    assert acl_hash([a, b]) == acl_hash([b, a]) != acl_hash([a])


# ------------------------------------------------------------------------------- Fabric adapter
class _FakeGateway:
    """Speaks the gateway's HTTP protocol, backed by a hash chain, so the adapter is tested without Fabric."""

    def __init__(self):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        from authz_rag.db import Database
        from authz_rag.ledger import EndorsementError, HashChainLedger, LedgerConflict
        chain = HashChainLedger(Database(":memory:"))
        self.chain = chain

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, data):
                b = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path == "/keys":
                    return self._send(200, chain.public_keys())
                ref = self.path.removeprefix("/history/")
                self._send(200, [e.to_json() for e in chain.history(ref)])

            def do_POST(self):
                d = json.loads(self.rfile.read(int(self.headers["content-length"])))
                if self.path == "/keys":
                    chain.register_key(d["key_id"], d["public_hex"])
                    return self._send(200, {"ok": True})
                try:
                    self._send(200, {"tx_id": chain.anchor(LedgerEvent.from_json(d))})
                except LedgerConflict as e:
                    self._send(409, {"error": str(e)})
                except EndorsementError as e:
                    self._send(400, {"error": str(e)})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"


def _fabric_world(url):
    s = build_system(Settings(ledger="fabric", ledger_url=url))
    seed_prd(s)
    s.ledger.backfill()
    return s


def test_fabric_adapter_protocol_end_to_end():
    gw = _FakeGateway()
    try:
        s = _fabric_world(gw.url)
        assert s.ledger.verify(SOP)["agrees"] and s.ledger.verify(SOP)["ledger"] == "fabric"
        s.policy.reassign(SOP, "F2", [AclEntry("tenant", "F2")])
        assert s.ledger.verify(SOP)["history"][-1]["event"] == "reassign"
        forged = replace(Keyring("other").sign(ev(doc_ref=s.ledger.doc_ref(SOP), acl_hash="c" * 64)))
        with pytest.raises(EndorsementError):
            s.ledger.ledger.anchor(forged)                 # gateway 400 surfaces as an endorsement error
    finally:
        gw.srv.shutdown()


def test_fabric_unreachable_queues_and_revoke_still_applies():
    s = build_system(Settings(ledger="fabric", ledger_url="http://127.0.0.1:9"))
    seed_prd(s)                                            # anchors fail -> queued, queries unaffected
    assert "333 Nm" in s.answerer.ask(U["f1_eng"], TQ).answer
    s.policy.revoke(SOP, AclEntry("department", "F1:maintenance"))
    assert s.answerer.ask(U["f1_eng"], TQ).refused
    assert s.ledger_reconciler.run()["ledger_unavailable"]
    with pytest.raises(LedgerPending):
        s.policy.grant(SOP, AclEntry("department", "F1:maintenance"))


@pytest.mark.skipif(not __import__("os").environ.get("FABRIC_GATEWAY_URL"), reason="needs a running Fabric network")
def test_live_fabric():
    import os
    s = _fabric_world(os.environ["FABRIC_GATEWAY_URL"])
    assert s.ledger.verify(SOP)["agrees"]
    s.policy.revoke(SOP, AclEntry("role", "F1:admin"))
    s.policy.grant(SOP, AclEntry("user", "f1_op"))                  # endorsed by F1 + platform on Fabric
    assert s.ledger.verify(SOP)["agrees"] and s.ledger_reconciler.run()["mismatched"] == []
    fab, ref = s.ledger.ledger, s.ledger.doc_ref(SOP)
    last = fab.history(ref)[-1]
    k = Keyring(s.settings.signing_seed)
    good = dict(doc_ref=ref, event="grant", acl_hash="e" * 64, prev_version=last.policy_version, prev_acl_hash=last.acl_hash,
                policy_version=last.policy_version + 1)
    forged = Keyring("attacker").sign(ev(**good))                   # chaincode checks tenant signatures
    with pytest.raises(EndorsementError):
        fab.anchor(forged)
    with pytest.raises(LedgerConflict):                             # chaincode checks the starting state
        fab.anchor(k.sign(ev(**{**good, "prev_version": last.policy_version - 1})))
    s.db.execute("INSERT INTO acl_entries (doc_id, principal_type, principal_id) VALUES (?, 'tenant', 'F2')", (SOP,))
    assert s.ledger_reconciler.run()["mismatched"] == [SOP]           # silent edit caught against Fabric
    assert s.answerer.ask(U["f2_eng"], TQ).refused


def test_legit_change_cannot_launder_a_silent_edit(w):
    # A silent registry edit, then a legitimate revoke: the revoke's anchor claims a starting state the
    # ledger never attested, so the ledger refuses it and the document is quarantined.
    w.db.execute("INSERT INTO acl_entries (doc_id, principal_type, principal_id) VALUES (?, 'tenant', 'F2')", (SOP,))
    w.policy.revoke(SOP, AclEntry("role", "F1:admin"))
    assert w.registry.get_policies([SOP])[SOP].status == "quarantined"
    assert not w.ledger.verify(SOP)["agrees"]                       # the ledger still holds the truth
    assert w.answerer.ask(U["f2_eng"], TQ).refused
    with pytest.raises(LedgerConflict):
        w.policy.grant(SOP, AclEntry("user", "f1_op"))              # grants are refused, not applied
    assert AclEntry("user", "f1_op") not in w.registry.get_policies([SOP])[SOP].acl


def test_ledger_refuses_out_of_order_transitions(w):
    ref = w.ledger.doc_ref(SOP)
    last = w.ledger.ledger.history(ref)[-1]
    k = Keyring(w.settings.signing_seed)
    stale = k.sign(ev(doc_ref=ref, event="revoke", acl_hash="d" * 64, prev_version=last.policy_version - 1,
                      prev_acl_hash=last.acl_hash))
    with pytest.raises(LedgerConflict):
        w.ledger.ledger.anchor(stale)
    with pytest.raises(LedgerConflict):
        w.ledger.ledger.anchor(k.sign(ev(doc_ref=ref, event="register")))
