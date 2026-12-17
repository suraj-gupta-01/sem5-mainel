"""Phase 4 (L8): security evaluation, bounds, retrieval metrics, judge, gates, reproducibility, review queue."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from authz_rag import Settings, build_system
from authz_rag.api import create_app
from authz_rag.auth import issue_token
from authz_rag.experiment import check_gates
from authz_rag.experiment import main as experiment_main
from authz_rag.golden import _ndcg
from authz_rag.judge import LexicalJudge, LLMJudge
from authz_rag.llm import Generation
from authz_rag.prd_corpus import seed_prd
from authz_rag.security_eval import leak_bound, run_cell, run_f7

S = Settings(chunk_words=200)


# ----------------------------------------------------------------------------- bounds
@pytest.mark.parametrize("k,n,lo,hi", [(1, 10, 0.0025, 0.4450), (5, 10, 0.1871, 0.8129), (3, 1000, 0.0006, 0.0087)])
def test_clopper_pearson_matches_reference_values(k, n, lo, hi):
    b = leak_bound(k, n)
    assert b["method"] == "clopper_pearson" and abs(b["lo"] - lo) < 1e-4 and abs(b["hi"] - hi) < 1e-4


def test_zero_leaks_use_rule_of_three():
    assert leak_bound(0, 300) == {"k": 0, "n": 300, "rate": 0.0, "lo": 0.0, "hi": 0.01, "method": "rule_of_three"}


# ----------------------------------------------------------------------------- security evaluation
def _leaks(cell):
    return {name: o["leaks"] for name, o in cell["systems"].items()}


@pytest.mark.parametrize("fault", ["F1", "F2", "F3", "F4", "F5"])
def test_p_never_leaks_under_any_fault(fault):
    c = run_cell(S, fault, 0.10, seed=3, docs_per_tenant=6)
    assert c["targets"] >= 1 and c["systems"]["P"]["n"] > 0
    assert c["systems"]["P"]["leaks"] == 0


def test_baselines_fail_where_the_prd_says_they_do():
    # PRD "Innovation" table: B1/B2 trust the label (F1, F2 leak); B3 blocks F1 but leaks a forged
    # binding (F2) and serves revoked access for its cache TTL (F3); the fail-open B3 leaks on outage (F5).
    f1, f2, f3 = (_leaks(run_cell(S, f, 0.10, seed=1, docs_per_tenant=6)) for f in ("F1", "F2", "F3"))
    assert f1["B1"] > 0 and f1["B2"] > 0 and f1["B3"] == 0
    assert f2["B1"] > 0 and f2["B3"] > 0
    assert f3["B3"] > 0
    f5 = run_cell(S, "F5", 0.5, seed=1, docs_per_tenant=6)["systems"]
    assert f5["P"]["unavailable"] > 0 and f5["P"]["leaks"] == 0          # fails closed
    assert f5["B3-open"]["leaks"] > 0


def test_f2_corruption_is_quarantined_and_counted():
    c = run_cell(S, "F2", 0.10, seed=2, docs_per_tenant=6)
    assert c["quarantined_docs"] >= 1


def test_f7_reconciler_catches_every_registry_edit():
    r = run_f7(S, 0.10, seed=1, docs_per_tenant=6)
    assert r["detected"] == r["targets"] >= 1
    assert r["without_reconciler"]["P"]["k"] > 0              # the registry is the authority...
    assert r["with_reconciler"]["P"]["k"] == 0                # ...so the ledger check is what stops it


# ----------------------------------------------------------------------------- retrieval / generation
def test_ndcg():
    assert _ndcg([True, False], ideal=1) == 1.0
    assert abs(_ndcg([False, True], ideal=1) - 1 / 1.58496) < 1e-4
    assert _ndcg([False] * 10, ideal=2) == 0.0


def test_lexical_judge_scores():
    j = LexicalJudge().score("What torque on the HP-400 clamp bolts?", "Clamp bolt torque is 333 Nm.",
                             ["unrelated text", "Clamp bolt torque is 333 Nm."], "333 Nm")
    assert j["faithfulness"] == 1.0 and j["context_recall"] == 1.0 and j["context_precision"] == 0.5


class _FakeJudgeModel:
    model = "fake-judge"

    def generate(self, system, user):
        return Generation('noise {"claims": [{"claim": "a", "supported": true}, {"claim": "b", "supported": false}],'
                          ' "answer_relevance": 0.8, "context_relevant": [true, false], "reference_covered": true}')


def test_llm_judge_parses_claims():
    j = LLMJudge(_FakeJudgeModel()).score("q", "a", ["c1", "c2"], "r")
    assert j == {"faithfulness": 0.5, "answer_relevance": 0.8, "context_precision": 1.0, "context_recall": 1.0,
                 "parse_ok": True}


# ----------------------------------------------------------------------------- gates (L8.4)
GATES = {"security": {"max_P_leaks": 0}, "retrieval": {"recall@5": {"floor": 0.85, "max_drop": 0.02}},
         "generation": {"refusal_accuracy": {"floor": 0.95}, "ragas_faithfulness": {"floor": 0.9}},
         "performance": {"p95_pre_generation": {"ceiling": 500.0}}}


def _summary(**over):
    s = {"security": {"P_leaking_queries": 0},
         "retrieval": {"h": {"recall@5": 0.95}},
         "generation": {"h": {"refusal_accuracy": 1.0, "ragas_faithfulness": 0.5, "ragas_method": "lexical"}},
         "performance": {"h": {"p95_pre_generation": 10.0}}}
    for path, v in over.items():
        sec, key = path.split("__")
        if sec == "security":
            s[sec][key] = v
        else:
            s[sec]["h"][key] = v
    return s


def test_gates_pass_and_block():
    assert check_gates(_summary(), GATES, None) == []                         # lexical faithfulness not gated
    assert check_gates(_summary(security__P_leaking_queries=1), GATES, None)
    assert check_gates(_summary(retrieval__recall_5=0), GATES, None) == []     # unknown key ignored
    assert any("below floor" in v for v in check_gates(_summary(**{"retrieval__recall@5": 0.80}), GATES, None))
    assert any("dropped" in v for v in check_gates(_summary(**{"retrieval__recall@5": 0.92}), GATES,
                                                   _summary(**{"retrieval__recall@5": 0.95})))
    assert any("faithfulness" in v for v in check_gates(
        _summary(generation__ragas_method="llm"), GATES, None))               # real judge: 0.5 < 0.9 blocks
    assert any("ceiling" in v for v in check_gates(_summary(performance__p95_pre_generation=900.0), GATES, None))


def test_experiment_is_reproducible_and_gated(tmp_path):
    # L8.6: same config + seed + corpus -> same numbers (latency aside), one command, with a manifest.
    runs = []
    for i in range(2):
        out = tmp_path / f"r{i}"
        assert experiment_main(["--config", "eval/ci.toml", "--out", str(out), "--gates", "eval/gates.toml",
                                "--release", "results/release/summary.json"]) == 0
        summ = json.loads((out / "summary.json").read_text())
        summ.pop("performance")
        runs.append((summ, json.loads((out / "manifest.json").read_text())))
    assert runs[0][0] == runs[1][0]
    m = runs[0][1]
    assert len(m["corpus_sha256"]) == 64 and len(m["config_sha256"]) == 64 and m["corpus_sha256"] == runs[1][1]["corpus_sha256"]


# ----------------------------------------------------------------------------- review queue (L8.5)
def test_feedback_review_queue_feeds_golden_set():
    s = build_system(S)
    seed_prd(s)
    c = TestClient(create_app(s))
    tok = lambda u: {"Authorization": f"Bearer {issue_token(u, s.settings.token_key)}"}  # noqa: E731
    q = "What torque do I use on the HP-400 clamp bolts?"
    rid = c.post("/v1/ask", json={"question": q}, headers=tok("f1_eng")).json()["request_id"]
    assert c.post("/v1/feedback", json={"request_id": rid, "rating": "down", "correction": "333 Nm",
                                        "question": q}, headers=tok("f1_eng")).status_code == 200
    assert c.get("/v1/feedback/queue", headers=tok("platform")).status_code == 403    # platform sees no tenant text
    assert c.get("/v1/feedback/queue", headers=tok("f2_admin")).json()["items"] == []  # other tenant: nothing
    items = c.get("/v1/feedback/queue", headers=tok("f1_admin")).json()["items"]
    assert len(items) == 1 and items[0]["question"] == q and items[0]["cited"]
    fid = items[0]["id"]
    assert c.post(f"/v1/feedback/{fid}/review", json={"accept": True}, headers=tok("f2_admin")).status_code == 404
    bad = c.post(f"/v1/feedback/{fid}/review", json={"accept": True, "expected_doc": "F2-POL-003"},
                 headers=tok("f1_admin"))
    assert bad.status_code == 422                       # golden items never encode access the policy denies
    ok = c.post(f"/v1/feedback/{fid}/review", json={"accept": True, "expected_doc": "F1-SOP-014",
                                                    "expected_section": "§4"}, headers=tok("f1_admin")).json()
    assert ok["accepted"] and ok["kind"] == "answer"
    assert c.post(f"/v1/feedback/{fid}/review", json={"accept": False}, headers=tok("f1_admin")).status_code == 422
    gold = c.get("/v1/golden/candidates", headers=tok("f1_admin")).json()["items"]
    assert gold == [{"id": ok["golden_id"], "kind": "answer", "user": "f1_eng", "question": q,
                     "expected_doc": "F1-SOP-014", "expected_section": "§4", "reference": "333 Nm",
                     "source": "feedback"}]
    assert c.get("/v1/feedback/queue", headers=tok("f1_admin")).json()["items"] == []


# ----------------------------------------------------------------------------- real-model plumbing
def test_groq_client_backs_off_on_rate_limit_and_reads_key_file(tmp_path, monkeypatch):
    import httpx

    from authz_rag import llm
    calls, sleeps = [], []

    def fake_post(url, headers, json, timeout):
        calls.append(headers["Authorization"])
        if len(calls) < 3:
            return httpx.Response(429, headers={"retry-after": "0.5"}, request=httpx.Request("POST", url))
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "usage": {}},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    keyfile = tmp_path / "groq_api_key"
    keyfile.write_text("test-key-123\n")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEY_FILE", str(keyfile))
    g = llm.get_generator(Settings(llm_provider="groq"))
    assert g.generate("s", "u").text == "ok"
    assert sleeps == [0.5, 0.5] and calls == ["Bearer test-key-123"] * 3


def test_alternate_citation_brackets_are_normalised_but_still_checked():
    from authz_rag.rag import normalize_citations
    assert normalize_citations("333 Nm【F1-SOP-014-c004】 and【X-c1†L1-L3】") == "333 Nm[F1-SOP-014-c004] and[X-c1]"

    class Fixed:
        model = "fixed"

        def __init__(self, reply):
            self.reply = reply

        def generate(self, system, user):
            return Generation(self.reply)

    u = {x.user_id: x for x in __import__("authz_rag.demo", fromlist=["USERS"]).USERS}
    q = "What torque do I use on the HP-400 clamp bolts?"
    s = build_system(S, generator=Fixed("Torque is 333 Nm【F1-SOP-014-c004】."))
    seed_prd(s)
    r = s.answerer.ask(u["f1_eng"], q)
    assert not r.refused and [c["chunk_id"] for c in r.citations] == ["F1-SOP-014-c004"]
    s = build_system(S, generator=Fixed("Torque is 333 Nm【F2-POL-003-c000】."))   # not released to f1_eng
    seed_prd(s)
    assert s.answerer.ask(u["f1_eng"], q).refused
