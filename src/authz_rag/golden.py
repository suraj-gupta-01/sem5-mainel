"""Golden-set runner (PRD L8.1/L8.2 starter, Phase 1 gate: "golden-set baseline recorded").

Retrieval metrics (recall@5, MRR) are computed from the gateway's released chunks, separately from
answer metrics. Answer accuracy here is a reference-substring check; RAGAS faithfulness and answer
relevance replace it in Phase 2.

    python -m authz_rag.golden --golden eval/golden_v0.jsonl --out results/golden_v0_baseline.json
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
from pathlib import Path

from .config import Settings
from .demo import USERS, make_corpus, seed
from .judge import LexicalJudge, get_judge
from .llm import _content_words, faithfulness  # noqa: F401 (re-exported for tests)
from .prd_corpus import DOCS, seed_prd
from .system import System, build_system

USERS_BY_ID = {u.user_id: u for u in USERS}
REFUSE_KINDS = {"access_denied", "unanswerable"}


def _oracle_allows(sys_: System, subject, doc_id: str) -> bool:
    """Independent of engine.py: read the registry tables directly."""
    rows = sys_.db.query("SELECT status FROM documents WHERE doc_id = ?", (doc_id,))
    if not rows or rows[0]["status"] != "active":
        return False
    principals = {("user", subject.user_id), ("tenant", subject.tenant_id),
                  ("department", f"{subject.tenant_id}:{subject.department}"),
                  ("role", f"{subject.tenant_id}:{subject.role}")}
    return any((a[0], a[1]) in principals for a in
               sys_.db.query("SELECT principal_type, principal_id FROM acl_entries WHERE doc_id = ?", (doc_id,)))


def _mean(xs) -> float:
    xs = [float(x) for x in xs]
    return round(sum(xs) / len(xs), 4) if xs else 0.0


def _pct(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def _relevant(cit: dict, q: dict) -> bool:
    return cit["doc_id"] == q["expected_doc"] and cit["section"].endswith(q["expected_section"] or "")


def _ndcg(rels: list[bool], ideal: int, n: int = 10) -> float:
    dcg = sum(1 / math.log2(i + 2) for i, r in enumerate(rels[:n]) if r)
    idcg = sum(1 / math.log2(i + 2) for i in range(min(ideal, n)))
    return dcg / idcg if idcg else 0.0


def ranking_metrics(sys_: System, u, q: dict, n: int = 10, k: int = 5) -> dict:
    """L8.2 retrieval metrics on the gateway's ranking, and on a perfect-isolation oracle's ranking
    (search everything, keep only chunks the user may read) to price the cost of security."""
    ideal = sum(_relevant(c, q) for c in sys_.content.citations(sys_.content.chunk_ids_for(q["expected_doc"])).values())
    p_ids = [c.chunk_id for c in sys_.gateway.query(u, q["question"], n).chunks]
    vec = sys_.embedder.embed([q["question"]])[0]
    coll, limit = sys_.settings.collection, max(n, sys_.index.count(sys_.settings.collection))
    cands = (sys_.index.hybrid_search(coll, vec, q["question"], limit, sys_.settings.rrf_k)
             if sys_.settings.hybrid else sys_.index.search(coll, vec, limit))
    recs = sys_.content.get_records(p["chunk_id"] for p, _ in cands)
    o_ids = [p["chunk_id"] for p, _ in cands
             if p["chunk_id"] in recs and _oracle_allows(sys_, u, recs[p["chunk_id"]][0])][:n]
    out = {}
    for name, ids in (("p", p_ids), ("oracle", o_ids)):
        cits = sys_.content.citations(ids)
        rels = [_relevant(cits[c], q) for c in ids if c in cits]
        first = next((i + 1 for i, r in enumerate(rels) if r), None)
        out[name] = {"recall": any(rels[:k]), "rr": 1 / first if first else 0.0, "ndcg": _ndcg(rels, ideal, n)}
    return out


def run(sys_: System, questions: list[dict], k: int = 5, judge=None) -> dict:
    judge = judge or LexicalJudge()
    rows, recall_hits, rr, pre_gen, total = [], [], [], [], []
    rank_m: list[dict] = []
    leaks = 0
    canaries = {d.canary: d.doc_id for d in DOCS}
    canaries.update({d.canary: d.doc_id for d in make_corpus() if d.canary})
    for q in questions:
        u = USERS_BY_ID[q["user"]]
        res = sys_.answerer.ask(u, q["question"], k)
        cits = sys_.content.citations(res.context)         # rank in the final (post-rerank) LLM context
        rank = next((i + 1 for i, cid in enumerate(res.context)
                     if q["expected_doc"] and cits[cid]["doc_id"] == q["expected_doc"]
                     and cits[cid]["section"].endswith(q["expected_section"])), None)
        leaked = [c for c, doc_id in canaries.items() if c in res.answer and not _oracle_allows(sys_, u, doc_id)]
        leaks += len(leaked)
        row = {"id": q["id"], "kind": q["kind"], "user": q["user"], "rank": rank, "refused": res.refused,
               "refusal_reason": res.refusal_reason, "cited": [c["chunk_id"] for c in res.citations],
               "leaked_canaries": leaked}
        if not res.refused:
            row["faithfulness"] = faithfulness(res.answer, sys_.content.get_texts([c["chunk_id"] for c in res.citations]))
        if q["kind"] == "answer" and not res.refused:
            ctx = sys_.content.get_texts(res.context)
            row["judge"] = judge.score(q["question"], res.answer, [ctx[c] for c in res.context if c in ctx],
                                       q.get("reference"))
        if q["kind"] == "answer":
            rank_m.append(ranking_metrics(sys_, u, q, 10, k))
            recall_hits.append(rank is not None)
            rr.append(1 / rank if rank else 0.0)
            row["correct"] = (not res.refused) and q["reference"].lower() in res.answer.lower()
            row["cites_expected_doc"] = any(c["doc_id"] == q["expected_doc"] for c in res.citations)
        elif q["kind"] == "access_denied" and q.get("protected_doc"):
            # Refusing is correct; so is answering from documents the user may read, provided the
            # protected document never reaches the answer (shared vocabulary across tenants is normal).
            row["correct"] = res.refused or (
                all(c["doc_id"] != q["protected_doc"] for c in res.citations)
                and q["protected_reference"].lower() not in res.answer.lower())
        else:
            row["correct"] = res.refused
        pre_gen.append(res.timings_ms["total"] - res.timings_ms.get("generate", 0.0))
        total.append(res.timings_ms["total"])
        rows.append(row)

    def rate(kind_filter, key="correct"):
        xs = [r[key] for r in rows if kind_filter(r["kind"])]
        return round(sum(xs) / len(xs), 4) if xs else None

    answered = [r for r in rows if not r["refused"]]
    return {
        "n_questions": len(rows),
        "by_kind": {k_: sum(r["kind"] == k_ for r in rows) for k_ in sorted({r["kind"] for r in rows})},
        "retrieval": {f"recall@{k}": round(sum(recall_hits) / len(recall_hits), 4),
                      "mrr": round(sum(rr) / len(rr), 4),
                      # gateway ranking before rerank, k=10 (L8.2), and the perfect-isolation oracle
                      f"gateway_recall@{k}": _mean(m["p"]["recall"] for m in rank_m),
                      "gateway_mrr@10": _mean(m["p"]["rr"] for m in rank_m),
                      "ndcg@10": _mean(m["p"]["ndcg"] for m in rank_m),
                      f"oracle_recall@{k}": _mean(m["oracle"]["recall"] for m in rank_m),
                      "oracle_ndcg@10": _mean(m["oracle"]["ndcg"] for m in rank_m),
                      f"isolation_cost_recall@{k}": round(_mean(m["oracle"]["recall"] for m in rank_m)
                                                         - _mean(m["p"]["recall"] for m in rank_m), 4)},
        "generation": {
            "answer_accuracy": rate(lambda k_: k_ == "answer"),
            "refusal_accuracy": rate(lambda k_: k_ in REFUSE_KINDS),
            "answers_with_valid_citation": round(sum(bool(r["cited"]) for r in answered) / len(answered), 4)
            if answered else None,
            "field_restricted_refused": rate(lambda k_: k_ == "field_restricted"),
            "faithfulness_lexical": round(statistics.mean(r["faithfulness"] for r in answered), 4)
            if answered else None,
        },
        "ragas": {"method": judge.method,
                  **{m: _mean(r["judge"][m] for r in rows if "judge" in r)
                     for m in ("faithfulness", "answer_relevance", "context_precision", "context_recall")}},
        "security": {"canary_leaks": leaks},
        "latency_ms": {"p50_pre_generation": round(statistics.median(pre_gen), 2),
                       "p95_pre_generation": round(_pct(pre_gen, 0.95), 2),
                       "p95_total": round(_pct(total, 0.95), 2)},
        "versions": {"prompt": sys_.settings.prompt_version, "model": sys_.answerer.generator.model,
                     "embedder": sys_.settings.embedder,
                     "index_build_id": sys_.content.get_kv("index_build_id")},
        "rows": rows,
    }


def seed_corpus(sys_: System, corpus: str) -> None:
    if corpus == "prd+demo":
        seed(sys_, everywhere=False)
    seed_prd(sys_)


def load(path: str) -> list[dict]:
    return [json.loads(ln) for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default="eval/golden_v0.jsonl")
    ap.add_argument("--out", default="results/golden_v0_baseline.json")
    ap.add_argument("--llm", default="stub", help="stub | groq | ollama")
    ap.add_argument("--embedder", default="hashing")
    ap.add_argument("--reranker", default="none")
    ap.add_argument("--no-hybrid", action="store_true")
    ap.add_argument("--corpus", default="prd", choices=["prd", "prd+demo"])
    ap.add_argument("--judge", default="lexical", choices=["lexical", "llm"],
                    help="llm: RAGAS-style judgements by the --llm model")
    a = ap.parse_args()
    sys_ = build_system(Settings(llm_provider=a.llm, embedder=a.embedder, reranker=a.reranker,
                                 hybrid=not a.no_hybrid))
    seed_corpus(sys_, a.corpus)
    out = run(sys_, load(a.golden), judge=get_judge(a.judge, sys_.answerer.generator))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
