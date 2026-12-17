"""Answer pipeline (PRD L1): question -> gateway retrieval -> prompt -> generation -> citation check.

The only chunks that reach the prompt are those the IntegrityGateway released (L1.2). A registry
failure raises AuthzUnavailable before any LLM call (fail closed). Citations come from the trusted
content store, and any cited id outside the released set is dropped (L1.4).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterator, Optional

from .config import Settings
from .gateway import IntegrityGateway
from .governance import INJECTION_REDACTION, authority, mask_pii, redact_injection
from .llm import NOT_FOUND, Generator, faithfulness
from .models import RetrievedChunk, Subject
from .rerank import NoReranker, Reranker
from .stores import AuditLog, ContentStore

REFUSAL = "I could not find this in your documents."
_CITE = re.compile(r"\[([A-Za-z0-9_.:\-]+)\]")
# Some models (gpt-oss) cite as 【id】 or 【id†L1-L3】: normalise to [id] before checking citations.
_ALT_CITE = re.compile(r"【([A-Za-z0-9_.:\-]+)(?:†[^】]*)?】")


def normalize_citations(text: str) -> str:
    return _ALT_CITE.sub(r"[\1]", text)


@lru_cache(maxsize=None)
def load_prompt(version: str) -> tuple[str, str]:
    raw = (Path(__file__).parent / "prompts" / f"{version}.txt").read_text(encoding="utf-8")
    system, user = raw.split("=====USER=====\n", 1)
    return system.strip(), user


def _escape(text: str) -> str:
    """Retrieved text is data: it must not be able to close or open a chunk tag (L6.5)."""
    return text.replace("<", "&lt;").replace(">", "&gt;")


@dataclass
class AskResult:
    request_id: str
    answer: str
    refused: bool
    refusal_reason: Optional[str]
    citations: list[dict]
    prompt_version: str
    model: str
    index_build_id: Optional[str]
    policy_epoch: Optional[int]
    timings_ms: dict[str, float] = field(default_factory=dict)
    usage: dict[str, int] = field(default_factory=dict)
    freshness_warnings: list[str] = field(default_factory=list)
    reranker: str = "none"
    context: list[str] = field(default_factory=list)      # chunk ids given to the LLM, in order (no text)


@dataclass
class _Prepared:
    request_id: str
    epoch: Optional[int]
    chunks: list[RetrievedChunk]
    meta: dict[str, dict]
    system: str
    user: str
    t0: float
    timings: dict[str, float]
    refusal: Optional[str] = None
    redacted: int = 0
    denied: dict = field(default_factory=dict)          # operator-side only (logs, metrics), never returned
    scores: list = field(default_factory=list)
    cache_hits: int = 0
    cache_misses: int = 0
    start_ns: int = 0


class Answerer:
    def __init__(self, s: Settings, gateway: IntegrityGateway, content: ContentStore, generator: Generator,
                 audit: AuditLog, reranker: Optional[Reranker] = None, pii_mode=lambda tenant: "mask"):
        self.s, self.gateway, self.content, self.generator, self.audit = s, gateway, content, generator, audit
        self.reranker = reranker or NoReranker()
        self.pii_mode = pii_mode
        self.observer = None                     # obs.Observer: metrics, trace and text-free log (L7)

    def _accept(self, filters: Optional[dict]):
        """User metadata filters (L4.4): doc_type, equipment. Checked against trusted doc_meta."""
        if not filters:
            return None

        def ok(doc_id: str) -> bool:
            m = self.content.get_meta([doc_id]).get(doc_id) or {}
            if filters.get("doc_type") and m.get("doc_type") != filters["doc_type"]:
                return False
            return not filters.get("equipment") or filters["equipment"] in (m.get("equipment") or [])
        return ok

    def _rerank(self, question: str, chunks: list[RetrievedChunk], k: int) -> list[RetrievedChunk]:
        """Cross-encoder on the authorized set only (L4.2) + source authority (L5.5)."""
        ce = self.reranker.scores(question, [c.text for c in chunks])
        if ce is None:
            return chunks[:k]
        meta = self.content.get_meta(c.doc_id for c in chunks)
        auth = [authority(meta.get(c.doc_id, {}).get("doc_type"), bool(meta.get(c.doc_id, {}).get("draft")))
                for c in chunks]
        order = sorted(range(len(chunks)), key=lambda i: -(ce[i] + self.s.authority_weight * auth[i]))
        return [chunks[i] for i in order[:k]]

    # ------------------------------------------------------------------------------- prepare
    def _prepare(self, subject: Subject, question: str, k: Optional[int],
                 filters: Optional[dict] = None) -> _Prepared:
        t0, start_ns = time.perf_counter(), time.time_ns()
        question = " ".join(question.split())          # rewrite stage: whitespace normalisation only
        rewrite_ms = (time.perf_counter() - t0) * 1000
        k = k or self.s.k
        pool = max(k, self.s.rerank_pool) if not isinstance(self.reranker, NoReranker) else k
        r = self.gateway.query(subject, question, pool, accept=self._accept(filters))  # may raise AuthzUnavailable
        t1 = time.perf_counter()
        r.chunks = self._rerank(question, r.chunks, k)
        r.timings_ms["rerank"] = (time.perf_counter() - t1) * 1000
        meta = self.content.citations(c.chunk_id for c in r.chunks)
        system, tmpl = load_prompt(self.s.prompt_version)
        p = _Prepared(r.request_id, r.epoch, r.chunks, meta, system, "", t0, {**r.timings_ms, "rewrite": rewrite_ms},
                      denied=dict(r.denied), scores=[c.score for c in r.chunks], cache_hits=r.cache_hits,
                      cache_misses=r.cache_misses, start_ns=start_ns)
        if not r.chunks:
            p.refusal = "no_authorized_context"
        elif max(c.score for c in r.chunks) < self.s.refusal_min_score:
            p.refusal = "low_retrieval_score"
        else:
            texts = [redact_injection(c.text) for c in r.chunks]            # L6.5
            p.redacted = sum(x.count(INJECTION_REDACTION) for x in texts)
            ctx = "\n".join(
                f'<chunk id="{c.chunk_id}" title="{_escape(meta[c.chunk_id]["title"])}" '
                f'section="{_escape(meta[c.chunk_id]["section"])}">\n{_escape(x)}\n</chunk>'
                for c, x in zip(r.chunks, texts))
            p.user = tmpl.format(context=ctx, question=_escape(question))
        p.timings["prompt"] = (time.perf_counter() - t0) * 1000 - p.timings.get("total", 0)
        return p

    # ------------------------------------------------------------------------------ finalize
    def _finalize(self, subject: Subject, p: _Prepared, text: Optional[str], usage: dict) -> AskResult:
        tc = time.perf_counter()
        refusal = p.refusal
        citations: list[dict] = []
        answer = REFUSAL
        if refusal is None:
            assert text is not None
            text = normalize_citations(text)
            released = {c.chunk_id for c in p.chunks}
            cited = list(dict.fromkeys(m for m in _CITE.findall(text) if m in released))
            cleaned = _CITE.sub(lambda m: m.group(0) if m.group(1) in released else "", text).strip()
            if NOT_FOUND in text:
                refusal = "model_not_found"
            elif not cited:
                refusal = "no_valid_citation"          # an uncited answer is never returned (provenance)
            else:
                answer, citations = cleaned, [p.meta[c] for c in cited]
                if self.pii_mode(subject.tenant_id) != "off":
                    answer = mask_pii(answer)                                 # L6.6
        warnings = [f"{c['title']} (rev {c['revision']}) was due for review on {c['review_due']}."
                    for c in {c["doc_id"]: c for c in citations}.values() if c["review_overdue"]]   # L5.4
        p.timings["cite_check"] = (time.perf_counter() - tc) * 1000
        p.timings["total"] = (time.perf_counter() - p.t0) * 1000
        res = AskResult(p.request_id, answer, refusal is not None, refusal, citations, self.s.prompt_version,
                        self.generator.model, self.content.get_kv("index_build_id"), p.epoch, p.timings, usage,
                        warnings, self.reranker.name, [c.chunk_id for c in p.chunks])
        # Audit: ids and versions only, never question or answer text (L7.2).
        self.audit.event("answer", {"request_id": res.request_id, "user_id": subject.user_id,
                                    "refused": res.refused, "refusal_reason": refusal,
                                    "cited": [c["chunk_id"] for c in citations],
                                    "released": [c.chunk_id for c in p.chunks],
                                    "prompt_version": res.prompt_version, "model": res.model,
                                    "index_build_id": res.index_build_id, "policy_epoch": res.policy_epoch,
                                    "reranker": res.reranker, "injection_redactions": p.redacted})
        if self.observer is not None:
            faith = None if res.refused else faithfulness(
                res.answer, self.content.get_texts([c["chunk_id"] for c in citations]))
            self.observer.record(subject, p, res, p.start_ns, faith)
        return res

    # --------------------------------------------------------------------------------- public
    def ask(self, subject: Subject, question: str, k: Optional[int] = None,
            filters: Optional[dict] = None) -> AskResult:
        p = self._prepare(subject, question, k, filters)
        if p.refusal:
            return self._finalize(subject, p, None, {})
        t = time.perf_counter()
        g = self.generator.generate(p.system, p.user)
        p.timings["generate"] = (time.perf_counter() - t) * 1000
        return self._finalize(subject, p, g.text,
                              {"prompt_tokens": g.prompt_tokens, "completion_tokens": g.completion_tokens})

    def ask_stream(self, subject: Subject, question: str, k: Optional[int] = None,
                   filters: Optional[dict] = None) -> Iterator[dict]:
        """Retrieval and authorization run before the first event, so AuthzUnavailable is raised to the
        caller (HTTP 503) instead of mid-stream. Citations arrive only in the final ``done`` event (L1.6),
        and that event's ``answer`` is the authoritative, citation-checked text."""
        p = self._prepare(subject, question, k, filters)

        def events() -> Iterator[dict]:
            parts: list[str] = []
            if not p.refusal:
                t = time.perf_counter()
                for tok in self.generator.stream(p.system, p.user):
                    parts.append(tok)
                    yield {"event": "token", "text": tok}
                p.timings["generate"] = (time.perf_counter() - t) * 1000
            res = self._finalize(subject, p, "".join(parts) if not p.refusal else None, {})
            yield {"event": "done", **res.__dict__}
        return events()
