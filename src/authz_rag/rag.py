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
from .llm import NOT_FOUND, Generator
from .models import RetrievedChunk, Subject
from .stores import AuditLog, ContentStore

REFUSAL = "I could not find this in your documents."
_CITE = re.compile(r"\[([A-Za-z0-9_.:\-]+)\]")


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


class Answerer:
    def __init__(self, s: Settings, gateway: IntegrityGateway, content: ContentStore, generator: Generator,
                 audit: AuditLog):
        self.s, self.gateway, self.content, self.generator, self.audit = s, gateway, content, generator, audit

    # ------------------------------------------------------------------------------- prepare
    def _prepare(self, subject: Subject, question: str, k: Optional[int]) -> _Prepared:
        t0 = time.perf_counter()
        r = self.gateway.query(subject, question, k)          # may raise AuthzUnavailable: no LLM call
        meta = self.content.citations(c.chunk_id for c in r.chunks)
        system, tmpl = load_prompt(self.s.prompt_version)
        p = _Prepared(r.request_id, r.epoch, r.chunks, meta, system, "", t0, dict(r.timings_ms))
        if not r.chunks:
            p.refusal = "no_authorized_context"
        elif max(c.score for c in r.chunks) < self.s.refusal_min_score:
            p.refusal = "low_retrieval_score"
        else:
            ctx = "\n".join(
                f'<chunk id="{c.chunk_id}" title="{_escape(meta[c.chunk_id]["title"])}" '
                f'section="{_escape(meta[c.chunk_id]["section"])}">\n{_escape(c.text)}\n</chunk>'
                for c in r.chunks)
            p.user = tmpl.format(context=ctx, question=_escape(question))
        p.timings["prompt"] = (time.perf_counter() - t0) * 1000 - p.timings.get("total", 0)
        return p

    # ------------------------------------------------------------------------------ finalize
    def _finalize(self, subject: Subject, p: _Prepared, text: Optional[str], usage: dict) -> AskResult:
        refusal = p.refusal
        citations: list[dict] = []
        answer = REFUSAL
        if refusal is None:
            assert text is not None
            released = {c.chunk_id for c in p.chunks}
            cited = list(dict.fromkeys(m for m in _CITE.findall(text) if m in released))
            cleaned = _CITE.sub(lambda m: m.group(0) if m.group(1) in released else "", text).strip()
            if NOT_FOUND in text:
                refusal = "model_not_found"
            elif not cited:
                refusal = "no_valid_citation"          # an uncited answer is never returned (provenance)
            else:
                answer, citations = cleaned, [p.meta[c] for c in cited]
        p.timings["total"] = (time.perf_counter() - p.t0) * 1000
        res = AskResult(p.request_id, answer, refusal is not None, refusal, citations, self.s.prompt_version,
                        self.generator.model, self.content.get_kv("index_build_id"), p.epoch, p.timings, usage)
        # Audit: ids and versions only, never question or answer text (L7.2).
        self.audit.event("answer", {"request_id": res.request_id, "user_id": subject.user_id,
                                    "refused": res.refused, "refusal_reason": refusal,
                                    "cited": [c["chunk_id"] for c in citations],
                                    "released": [c.chunk_id for c in p.chunks],
                                    "prompt_version": res.prompt_version, "model": res.model,
                                    "index_build_id": res.index_build_id, "policy_epoch": res.policy_epoch})
        return res

    # --------------------------------------------------------------------------------- public
    def ask(self, subject: Subject, question: str, k: Optional[int] = None) -> AskResult:
        p = self._prepare(subject, question, k)
        if p.refusal:
            return self._finalize(subject, p, None, {})
        t = time.perf_counter()
        g = self.generator.generate(p.system, p.user)
        p.timings["generate"] = (time.perf_counter() - t) * 1000
        return self._finalize(subject, p, g.text,
                              {"prompt_tokens": g.prompt_tokens, "completion_tokens": g.completion_tokens})

    def ask_stream(self, subject: Subject, question: str, k: Optional[int] = None) -> Iterator[dict]:
        """Retrieval and authorization run before the first event, so AuthzUnavailable is raised to the
        caller (HTTP 503) instead of mid-stream. Citations arrive only in the final ``done`` event (L1.6),
        and that event's ``answer`` is the authoritative, citation-checked text."""
        p = self._prepare(subject, question, k)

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
