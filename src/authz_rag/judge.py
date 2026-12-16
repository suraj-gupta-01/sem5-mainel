"""Generation metrics in the RAGAS style (PRD L8.2): faithfulness, answer relevance, context precision,
context recall, computed separately from retrieval metrics.

``LLMJudge`` asks a model (Groq or Ollama through the same Generator interface) for claim-level
judgements and returns JSON-scored metrics. ``LexicalJudge`` is the offline proxy used in CI and when
no model is configured; its numbers are labelled ``method: lexical`` and must not be reported as RAGAS.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from .llm import Generator, _content_words, faithfulness


def _ap(rels: list[bool]) -> float:
    """Average precision over the ranked context (RAGAS context precision)."""
    hits, total = 0, 0.0
    for i, r in enumerate(rels):
        if r:
            hits += 1
            total += hits / (i + 1)
    return total / hits if hits else 0.0


class LexicalJudge:
    method = "lexical"

    def score(self, question: str, answer: str, contexts: list[str], reference: Optional[str]) -> dict:
        ref = (reference or "").lower()
        qw = _content_words(question)
        return {
            "faithfulness": faithfulness(answer, {str(i): c for i, c in enumerate(contexts)}),
            "answer_relevance": len(qw & _content_words(answer)) / len(qw) if qw else 0.0,
            "context_precision": _ap([bool(ref) and ref in c.lower() for c in contexts]),
            "context_recall": float(bool(ref) and any(ref in c.lower() for c in contexts)),
        }


JUDGE_SYSTEM = (
    "You grade a retrieval-augmented answer. Reply with one JSON object only, no prose. Keys:\n"
    '"claims": list of {"claim": str, "supported": bool} for each factual claim in ANSWER, supported '
    "only if CONTEXT states it;\n"
    '"answer_relevance": number 0-1, how directly ANSWER addresses QUESTION;\n'
    '"context_relevant": list of bool, one per CONTEXT item, true if it helps produce REFERENCE;\n'
    '"reference_covered": bool, true if CONTEXT contains the facts in REFERENCE.'
)


class LLMJudge:
    method = "llm"

    def __init__(self, generator: Generator):
        self.g = generator

    def score(self, question: str, answer: str, contexts: list[str], reference: Optional[str]) -> dict:
        ctx = "\n".join(f"[{i}] {c}" for i, c in enumerate(contexts))
        user = f"QUESTION: {question}\nREFERENCE: {reference or '(none)'}\nANSWER: {answer}\nCONTEXT:\n{ctx}"
        raw = self.g.generate(JUDGE_SYSTEM, user).text
        m = re.search(r"\{.*\}", raw, re.S)
        try:
            j = json.loads(m.group(0)) if m else {}
        except json.JSONDecodeError:
            j = {}
        claims = j.get("claims") or []
        rel = [bool(x) for x in (j.get("context_relevant") or [])][:len(contexts)]
        return {
            "faithfulness": sum(bool(c.get("supported")) for c in claims) / len(claims) if claims else 1.0,
            "answer_relevance": float(j.get("answer_relevance", 0.0)),
            "context_precision": _ap(rel),
            "context_recall": float(bool(j.get("reference_covered"))),
            "parse_ok": bool(j),
        }


def get_judge(kind: str, generator: Optional[Generator] = None):
    if kind == "llm":
        if generator is None or getattr(generator, "model", "").startswith("stub"):
            raise ValueError("an LLM judge needs a real model: --llm groq (GROQ_API_KEY) or ollama")
        return LLMJudge(generator)
    return LexicalJudge()
