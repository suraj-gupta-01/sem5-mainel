"""Observability (PRD L7.1-L7.3): one trace per answer, text-free JSON logs, Prometheus metrics.

Nothing here ever receives document text: the observer gets ids, scores, reasons, counts and versions.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Optional

from opentelemetry import trace
from prometheus_client import Counter, Gauge, Histogram

from .engine import acl_permits
from .models import Reason

log = logging.getLogger("authz_rag.answer")
tracer = trace.get_tracer("authz_rag")

REQUESTS = Counter("authz_rag_http_requests_total", "HTTP requests", ["route", "status"])
LATENCY = Histogram("authz_rag_http_latency_seconds", "HTTP latency", ["route"],
                    buckets=(.01, .025, .05, .1, .25, .5, 1, 2, 5, 10))
ANSWERS = Counter("authz_rag_answers_total", "Answers by outcome", ["outcome"])
REFUSALS = Counter("authz_rag_refusals_total", "Refusals by reason", ["reason"])
DENIES = Counter("authz_rag_denies_total", "Chunk denials by reason", ["reason"])
EMPTY = Counter("authz_rag_empty_retrievals_total", "Requests with no authorized chunk")
CACHE = Counter("authz_rag_decision_cache_total", "Decision cache lookups", ["result"])
CANARY = Counter("authz_rag_canary_hits_total", "Answers containing a canary the asker may not read (leaks)")
LEDGER_MISMATCH = Counter("authz_rag_ledger_mismatch_total", "Documents quarantined for registry-ledger mismatch")
QUARANTINE_OPEN = Gauge("authz_rag_quarantine_open", "Open quarantine records")
FEEDBACK = Counter("authz_rag_feedback_total", "Thumbs feedback", ["rating"])
TOKENS = Counter("authz_rag_llm_tokens_total", "LLM tokens", ["kind"])
COST = Counter("authz_rag_cost_inr_total", "Estimated LLM cost in INR")
FAITH = Histogram("authz_rag_faithfulness", "Lexical faithfulness of answered questions",
                  buckets=(.5, .6, .7, .8, .9, .95, 1.0))
# Pre-create labelled series at 0: Prometheus' increase() cannot see a series whose first sample is
# already non-zero, so an alert on the first TAMPER after startup would otherwise never fire.
for _r in Reason:
    if _r != Reason.ALLOW:
        DENIES.labels(_r.value)
for _o in ("answered", "refused"):
    ANSWERS.labels(_o)
for _r in ("no_authorized_context", "low_retrieval_score", "model_not_found", "no_valid_citation"):
    REFUSALS.labels(_r)
for _r in ("up", "down"):
    FEEDBACK.labels(_r)
for _r in ("hit", "miss"):
    CACHE.labels(_r)

STAGES = ("rewrite", "retrieve", "authorize", "bind", "rerank", "prompt_build", "generate", "cite_check")


def stage_ms(timings: dict) -> dict[str, float]:
    """Map pipeline timings onto the PRD's eight spans (L7.1)."""
    return {"rewrite": timings.get("rewrite", 0.0),
            "retrieve": timings.get("epoch", 0.0) + timings.get("search", 0.0),
            "authorize": timings.get("decide", 0.0), "bind": timings.get("fetch", 0.0),
            "rerank": timings.get("rerank", 0.0), "prompt_build": timings.get("prompt", 0.0),
            "generate": timings.get("generate", 0.0), "cite_check": timings.get("cite_check", 0.0)}


def emit_trace(res, start_ns: int, attrs: dict) -> None:
    """Spans laid back to back from measured durations: the stages run strictly in sequence."""
    stages = stage_ms(res.timings_ms)
    end_ns = start_ns + int(res.timings_ms.get("total", sum(stages.values())) * 1e6)
    root = tracer.start_span("ask", start_time=start_ns, attributes=attrs)
    ctx = trace.set_span_in_context(root)
    t = start_ns
    for name in STAGES:
        d = max(int(stages[name] * 1e6), 1000)          # >= 1 us keeps span order unambiguous
        tracer.start_span(name, context=ctx, start_time=t).end(end_time=t + d)
        t += d
    root.end(end_time=max(end_ns, t))


class Observer:
    def __init__(self, s, registry, content, audit):
        self.s, self.registry, self.content, self.audit = s, registry, content, audit

    def canaries(self) -> dict[str, str]:
        raw = self.content.get_kv("canaries")
        return json.loads(raw) if raw else {}

    def leaked(self, subject, answer: str) -> list[str]:
        out = []
        for canary, doc_id in self.canaries().items():
            if canary in answer:
                rec = self.registry.get_policies([doc_id]).get(doc_id)
                if rec is None or rec.status != "active" or not acl_permits(subject, rec.acl):
                    out.append(canary)
        return out

    def record(self, subject, p, res, start_ns: int, faithfulness: Optional[float]) -> None:
        for reason, n in p.denied.items():
            DENIES.labels(reason).inc(n)
        CACHE.labels("hit").inc(p.cache_hits)
        CACHE.labels("miss").inc(p.cache_misses)
        if not p.chunks:
            EMPTY.inc()
        ANSWERS.labels("refused" if res.refused else "answered").inc()
        if res.refused:
            REFUSALS.labels(res.refusal_reason or "unknown").inc()
        tin, tout = res.usage.get("prompt_tokens", 0), res.usage.get("completion_tokens", 0)
        TOKENS.labels("prompt").inc(tin)
        TOKENS.labels("completion").inc(tout)
        cost = (tin * self.s.llm_cost_in_inr_per_1k + tout * self.s.llm_cost_out_inr_per_1k) / 1000
        COST.inc(cost)
        if faithfulness is not None:
            FAITH.observe(faithfulness)
        leaks = self.leaked(subject, res.answer)
        if leaks:                                  # should never happen; alert fires on any increase
            CANARY.inc(len(leaks))
            self.audit.event("canary_hit", {"request_id": res.request_id, "count": len(leaks)})
        emit_trace(res, start_ns, {"request_id": res.request_id, "tenant": subject.tenant_id,
                                   "refused": res.refused, "model": res.model, "prompt": res.prompt_version,
                                   "index_build_id": res.index_build_id or "", "policy_epoch": res.policy_epoch})
        # L7.2: ids, scores, reasons, tokens, latency, cost and versions; never document text.
        log.info(json.dumps({
            "request_id": res.request_id, "user": subject.user_id, "tenant": subject.tenant_id,
            "context": res.context, "scores": [round(x, 4) for x in p.scores], "denied": p.denied,
            "cited": [c["chunk_id"] for c in res.citations], "refused": res.refused,
            "refusal_reason": res.refusal_reason, "tokens": {"prompt": tin, "completion": tout},
            "cost_inr": round(cost, 4), "latency_ms": {k: round(v, 2) for k, v in res.timings_ms.items()},
            "versions": {"prompt": res.prompt_version, "model": res.model, "index": res.index_build_id,
                         "policy_epoch": res.policy_epoch, "reranker": res.reranker},
            "faithfulness": faithfulness, "canary_hits": len(leaks), "ts": time.time()}))

    def refresh_gauges(self) -> None:
        QUARANTINE_OPEN.set(len(self.registry.open_quarantine()))


def setup_tracing(service: str = "authz-rag", otlp_endpoint: Optional[str] = None) -> None:
    """Install an SDK tracer provider; export over OTLP/HTTP (Jaeger, Tempo) when an endpoint is given."""
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    if otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint)))
    trace.set_tracer_provider(provider)
