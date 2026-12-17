"""Phase 3 operations: L7 observability, blue-green index swap (L3.4), env/secret-file config (L6.3)."""
from __future__ import annotations

import json
import logging

import pytest
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from prometheus_client import REGISTRY

from authz_rag import Settings, build_system
from authz_rag.api import create_app
from authz_rag.auth import issue_token
from authz_rag.bluegreen import rebuild_and_swap, rollback
from authz_rag.config import settings_from_env
from authz_rag.faults import set_registry_fault, tamper_tenant
from authz_rag.llm import Generation, StubGenerator
from authz_rag.obs import STAGES
from authz_rag.prd_corpus import seed_prd
from conftest import U

TQ = "What torque do I use on the HP-400 clamp bolts?"
EXPORTER = InMemorySpanExporter()
_provider = TracerProvider()
_provider.add_span_processor(SimpleSpanProcessor(EXPORTER))
trace.set_tracer_provider(_provider)


def metric(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0.0


class Fixed(StubGenerator):
    def __init__(self, reply):
        self.reply = reply

    def generate(self, system, user):
        return Generation(self.reply, 100, 20)


def world(gen=None, **kw):
    s = build_system(Settings(**kw), generator=gen)
    seed_prd(s)
    return s


# ------------------------------------------------------------------------------------- L7.1 traces
def test_one_trace_per_answer_with_the_prd_spans():
    s = world()
    EXPORTER.clear()
    res = s.answerer.ask(U["f1_eng"], TQ)
    spans = EXPORTER.get_finished_spans()
    roots = [x for x in spans if x.name == "ask"]
    assert len(roots) == 1 and roots[0].attributes["request_id"] == res.request_id
    kids = [x for x in spans if x.parent is not None and x.parent.span_id == roots[0].context.span_id]
    assert [x.name for x in sorted(kids, key=lambda x: x.start_time)] == list(STAGES)
    assert all(x.context.trace_id == roots[0].context.trace_id for x in kids)
    assert not any("333 Nm" in str(v) for x in spans for v in x.attributes.values())   # no text in traces


# --------------------------------------------------------------------------------------- L7.2 logs
def test_answer_log_has_ids_versions_and_no_text(caplog):
    s = world()
    with caplog.at_level(logging.INFO, logger="authz_rag.answer"):
        res = s.answerer.ask(U["f1_eng"], TQ)
    rec = json.loads(caplog.records[-1].getMessage())
    assert rec["request_id"] == res.request_id and rec["cited"] and rec["context"]
    assert set(rec["versions"]) >= {"prompt", "model", "index", "policy_epoch"}
    assert "tokens" in rec and "cost_inr" in rec and "latency_ms" in rec
    text = caplog.records[-1].getMessage()
    assert "333 Nm" not in text and "clamp" not in text.lower() and TQ not in text


# ------------------------------------------------------------------------------------ L7.3 metrics
def test_deny_refusal_and_cache_metrics_move():
    s = world()
    tamper_tenant(s, "F2-POL-003", "F1")
    before = (metric("authz_rag_denies_total", reason="TAMPER") + metric("authz_rag_denies_total", reason="MISMATCH"),
              metric("authz_rag_refusals_total", reason="no_authorized_context"),
              metric("authz_rag_decision_cache_total", result="hit"))
    s.answerer.ask(U["f1_eng"], "What is the moisture limit for PA66 before moulding?")
    s.answerer.ask(U["f1_op"], TQ)
    s.answerer.ask(U["f1_op"], TQ)
    after = (metric("authz_rag_denies_total", reason="TAMPER") + metric("authz_rag_denies_total", reason="MISMATCH"),
             metric("authz_rag_refusals_total", reason="no_authorized_context"),
             metric("authz_rag_decision_cache_total", result="hit"))
    assert after[0] > before[0] and after[1] >= before[1] + 1 and after[2] > before[2]


def test_canary_leak_detector_fires_when_a_model_leaks():
    """Force a model to emit another tenant's canary next to a valid citation: the runtime detector,
    which the leak alert watches, must count it and audit it."""
    s = world(Fixed("Torque is 333 Nm; also CANARY-F2-QP9M2X [F1-SOP-014-c004]"))
    before = metric("authz_rag_canary_hits_total")
    s.answerer.ask(U["f1_eng"], TQ)
    assert metric("authz_rag_canary_hits_total") == before + 1
    assert s.db.query("SELECT COUNT(*) FROM audit_events WHERE kind = 'canary_hit'")[0][0] == 1
    s.answerer.generator = Fixed("Code CANARY-F1-HP4K7Q [F1-SOP-014-c004]")
    s.answerer.ask(U["f1_eng"], TQ)                           # own document's canary: not a leak
    assert metric("authz_rag_canary_hits_total") == before + 1


def test_metrics_endpoint_and_feedback():
    s = world(Fixed("Clamp bolt torque: 333 Nm [F1-SOP-014-c004]"))
    c = TestClient(create_app(s))
    tok = lambda u: {"Authorization": f"Bearer {issue_token(u, s.settings.token_key)}"}  # noqa: E731
    rid = c.post("/v1/ask", json={"question": TQ}, headers=tok("f1_eng")).json()["request_id"]
    down = metric("authz_rag_feedback_total", rating="down")
    assert c.post("/v1/feedback", json={"request_id": rid, "rating": "down", "correction": "use 333 Nm"},
                  headers=tok("f1_eng")).status_code == 200
    assert c.post("/v1/feedback", json={"request_id": rid, "rating": "up"},
                  headers=tok("f2_eng")).status_code == 404               # not your answer
    assert metric("authz_rag_feedback_total", rating="down") == down + 1
    body = c.get("/metrics").text
    assert 'authz_rag_http_requests_total{route="/v1/ask",status="200"}' in body
    assert "authz_rag_quarantine_open" in body and " Nm" not in body and "clamp" not in body.lower()


# --------------------------------------------------------------------------------- L3.4 blue-green
def test_blue_green_swap_and_rollback():
    s = world()
    first = s.index.alias_target("chunks")
    r = rebuild_and_swap(s)
    assert r["swapped"] and s.index.alias_target("chunks") == r["to"] != first
    assert "333 Nm" in s.answerer.ask(U["f1_eng"], TQ).answer
    assert rollback(s)["rolled_back"] and s.index.alias_target("chunks") == first
    assert "333 Nm" in s.answerer.ask(U["f1_eng"], TQ).answer


def test_rebuild_drops_forged_points_and_keeps_old_build_on_failure():
    s = world()
    tamper_tenant(s, "F2-POL-003", "F1")                     # corrupt the live build
    r = rebuild_and_swap(s)                                   # new build comes from trusted stores only
    assert r["swapped"]
    res = s.gateway.query(U["f1_eng"], "PA66 moisture limit", k=5)
    assert "TAMPER" not in res.denied and "MISMATCH" not in res.denied
    live = s.index.alias_target("chunks")
    names = lambda: {c.name for c in s.index.client.get_collections().collections}   # noqa: E731
    before = names()
    set_registry_fault(s, "down")
    r = rebuild_and_swap(s)
    assert not r["swapped"] and "registry" in r["why"]
    assert s.index.alias_target("chunks") == live and names() == before      # failed build dropped
    set_registry_fault(s, "none")


def test_api_rebuild_is_platform_only():
    s = world()
    c = TestClient(create_app(s))
    tok = lambda u: {"Authorization": f"Bearer {issue_token(u, s.settings.token_key)}"}  # noqa: E731
    assert c.post("/v1/index/rebuild", headers=tok("f1_admin")).status_code == 403
    assert c.post("/v1/index/rebuild", headers=tok("platform")).json()["swapped"]


# ---------------------------------------------------------------------------------- L6.3 config
def test_settings_from_env_reads_secret_files(tmp_path):
    seed = tmp_path / "seed"
    seed.write_bytes(b"prod-seed-from-secrets-manager\n")
    tok = tmp_path / "tok"
    tok.write_bytes(b"prod-token-key")
    s = settings_from_env({"AUTHZ_RAG_ENV": "prod", "AUTHZ_RAG_SIGNING_SEED_FILE": str(seed),
                           "AUTHZ_RAG_TOKEN_KEY_FILE": str(tok), "AUTHZ_RAG_K": "8", "AUTHZ_RAG_HYBRID": "0"})
    assert s.signing_seed == b"prod-seed-from-secrets-manager" and s.k == 8 and s.hybrid is False
    with pytest.raises(ValueError, match="default keys"):
        settings_from_env({"AUTHZ_RAG_ENV": "prod"})
