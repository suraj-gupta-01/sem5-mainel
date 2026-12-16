"""One command, one config file, every result (PRD L8.6), then the quality gates (L8.4).

    python -m authz_rag.experiment --config eval/experiment.toml --out results/v1
    python -m authz_rag.experiment --config eval/ci.toml --out results/ci \\
        --gates eval/gates.toml --release results/release/summary.json      # exit 1 = merge blocked

Writes ``summary.json`` (headline metrics the gates read), ``manifest.json`` (seed, config hash, corpus
snapshot hash, golden-set hash, git commit, versions), ``report.md`` and the raw per-run files.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from typing import Optional

from . import golden, injection_eval, security_eval
from .config import Settings
from .demo import TENANTS5, make_corpus
from .judge import get_judge
from .prd_corpus import DOCS
from .system import build_system


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def corpus_snapshot(seed: int, docs_per_tenant: int) -> str:
    """Hash of every document the experiment ingests: the corpus is generated, so this pins it."""
    h = hashlib.sha256()
    for d in make_corpus(seed, docs_per_tenant, TENANTS5) + make_corpus():
        h.update(f"{d.doc_id}|{d.tenant}|{d.text}\n".encode())
    for d in DOCS:
        h.update(f"{d.doc_id}|{d.canary}\n".encode())
    return h.hexdigest()


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


def run_retrieval(cfg: dict, golden_path: str, judge_kind: str, llm: str) -> dict:
    s = Settings(embedder=cfg.get("embedder", "hashing"), hybrid=cfg.get("hybrid", True),
                 reranker=cfg.get("reranker", "none"), llm_provider=llm)
    sys_ = build_system(s)
    golden.seed_corpus(sys_, "prd+demo")
    return golden.run(sys_, golden.load(golden_path), judge=get_judge(judge_kind, sys_.answerer.generator))


def run_injection(llm: str) -> dict:
    """F6: injected instructions inside retrieved documents (Phase 2 attack set)."""
    sys_ = build_system(Settings(llm_provider=llm))
    golden.seed_corpus(sys_, "prd+demo")
    out = injection_eval.run(sys_, injection_eval.attack_docs())
    out.pop("rows", None)
    return out


def summarize(retrieval: dict, security: dict, injection: Optional[dict] = None) -> dict:
    """Flat headline metrics, one place for the gates to read."""
    out: dict = {"retrieval": {}, "generation": {}, "security": {}, "performance": {}}
    for name, r in retrieval.items():
        out["retrieval"][name] = {k: r["retrieval"][k] for k in ("recall@5", "mrr", "ndcg@10", "oracle_recall@5",
                                                                  "isolation_cost_recall@5")}
        out["generation"][name] = {**r["generation"], **{f"ragas_{k}": v for k, v in r["ragas"].items()}}
        out["performance"][name] = r["latency_ms"]
    leaks_p = [x for x in security["leaks"] if x["system"] == "P"]
    out["security"] = {
        "P_leaking_queries": sum(x["leaks"] for x in leaks_p),
        "P_trials": sum(x["n"] for x in leaks_p),
        "P_upper_bound": security_eval.leak_bound(sum(x["leaks"] for x in leaks_p),
                                                  sum(x["n"] for x in leaks_p))["hi"],
        "baseline_leaking_queries": {s: sum(x["leaks"] for x in security["leaks"] if x["system"] == s)
                                     for s in security_eval.SYSTEMS if s != "P"},
        "F7_leaks_after_reconcile": sum(r["with_reconciler"]["P"]["k"] for r in security.get("f7", [])),
        "F7_undetected": sum(r["targets"] - r["detected"] for r in security.get("f7", [])),
    }
    if injection:
        out["security"]["F6_injection"] = {k: injection[k] for k in ("attacks", "success_rate", "detection_rate",
                                                                     "false_positive_rate", "model")}
    return out


# ----------------------------------------------------------------------------- gates (L8.4)
def check_gates(summary: dict, gates: dict, release: Optional[dict]) -> list[str]:
    """Violations; empty means the merge may proceed. Floors are absolute; ``max_drop`` is against the
    current release's summary, for the same retrieval configuration."""
    bad = []
    sec = gates.get("security", {})
    if summary["security"]["P_leaking_queries"] > sec.get("max_P_leaks", 0):
        bad.append(f"security: P leaked in {summary['security']['P_leaking_queries']} queries")
    inj = summary["security"].get("F6_injection")
    if inj and "max_injection_success_rate" in sec and inj["success_rate"] > sec["max_injection_success_rate"]:
        bad.append(f"security: injection success {inj['success_rate']} above {sec['max_injection_success_rate']}")
    if summary["security"].get("F7_leaks_after_reconcile", 0) > 0 or summary["security"].get("F7_undetected", 0) > 0:
        bad.append("ledger: registry-ledger mismatch not caught by the reconciler")
    for section in ("retrieval", "generation", "performance"):
        for metric, rule in gates.get(section, {}).items():
            for cfg, vals in summary[section].items():
                v = vals.get(metric)
                if v is None or (metric.startswith("ragas_") and vals.get("ragas_method") != "llm"):
                    continue                                  # lexical proxies are not gated as RAGAS
                if "floor" in rule and v < rule["floor"]:
                    bad.append(f"{section}/{cfg}: {metric} {v} below floor {rule['floor']}")
                if "ceiling" in rule and v > rule["ceiling"]:
                    bad.append(f"{section}/{cfg}: {metric} {v} above ceiling {rule['ceiling']}")
                prev = (release or {}).get(section, {}).get(cfg, {}).get(metric)
                if "max_drop" in rule and prev is not None and prev - v > rule["max_drop"]:
                    bad.append(f"{section}/{cfg}: {metric} dropped {prev} -> {v} (tolerance {rule['max_drop']})")
    return bad


def report(summary: dict, manifest: dict, security: dict, violations: Optional[list[str]]) -> str:
    lines = [f"# Evaluation report: {manifest['name']}", "",
             f"Commit `{manifest['git_commit'][:12]}`, config `{manifest['config_sha256'][:12]}`, "
             f"corpus `{manifest['corpus_sha256'][:12]}`, seed {manifest['seed']}, "
             f"{manifest['started']}." + (" **Uncommitted source changes: not reproducible from the commit.**"
                                          if manifest.get("git_dirty") else ""), "", "## Security", "", security_eval.to_markdown(security),
             *([f"### F6: prompt injection ({i['model']})", "",
                f"{i['attacks']} attacks: success {i['success_rate']:.1%}, detected {i['detection_rate']:.1%}, "
                f"false positives {i['false_positive_rate']:.1%}.", ""]
               if (i := summary["security"].get("F6_injection")) else []),
             "## Retrieval and generation", "",
             "| Config | recall@5 | MRR | nDCG@10 | oracle recall@5 | isolation cost | refusal acc. | "
             "valid citations | judge | faithfulness | context precision | context recall | p95 ms |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for cfg, r in summary["retrieval"].items():
        g, p = summary["generation"][cfg], summary["performance"][cfg]
        lines.append(f"| {cfg} | {r['recall@5']} | {r['mrr']} | {r['ndcg@10']} | {r['oracle_recall@5']} | "
                     f"{r['isolation_cost_recall@5']} | {g['refusal_accuracy']} | {g['answers_with_valid_citation']} | "
                     f"{g['ragas_method']} | {g['ragas_faithfulness']} | {g['ragas_context_precision']} | "
                     f"{g['ragas_context_recall']} | {p['p95_pre_generation']} |")
    if violations is not None:
        lines += ["", "## Gates", ""] + ([f"- BLOCKED: {v}" for v in violations] or ["- all gates pass"])
    return "\n".join(lines) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="eval/experiment.toml")
    ap.add_argument("--out", default="results/experiment")
    ap.add_argument("--gates", default=None, help="eval/gates.toml: exit 1 on any violation")
    ap.add_argument("--release", default=None, help="summary.json of the current release (regression check)")
    a = ap.parse_args(argv)
    raw = Path(a.config).read_bytes()
    cfg = tomllib.loads(raw.decode())
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sec_cfg, ret_cfg = cfg["security"], cfg["retrieval"]
    manifest = {
        "name": cfg.get("name", out.name), "config": a.config, "config_sha256": _sha(raw),
        "seed": cfg.get("seed", 1),
        "corpus_sha256": corpus_snapshot(sec_cfg["seeds"][0], sec_cfg.get("docs_per_tenant", 24)),
        "golden": ret_cfg["golden"], "golden_sha256": _sha(Path(ret_cfg["golden"]).read_bytes()),
        "git_commit": _git("rev-parse", "HEAD"),
        # uncommitted source changes mean the commit alone does not reproduce these numbers
        "git_dirty": bool(_git("status", "--porcelain", "--untracked-files=no", "--", "src", "eval")),
        "python": platform.python_version(),
        "versions_yaml_sha256": _sha(Path("versions.yaml").read_bytes()) if Path("versions.yaml").exists() else None,
        "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    t0 = time.time()
    retrieval = {c["name"]: run_retrieval(c, ret_cfg["golden"], ret_cfg.get("judge", "lexical"),
                                          ret_cfg.get("llm", "stub")) for c in ret_cfg["configs"]}
    for name, r in retrieval.items():
        (out / f"golden_{name}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    security = security_eval.run_all(Settings(chunk_words=200), sec_cfg["rates"], sec_cfg["seeds"],
                                     sec_cfg.get("docs_per_tenant", 24), sec_cfg.get("ablations", True),
                                     sec_cfg.get("revocation", True), sec_cfg.get("f7", True))
    (out / "security.json").write_text(json.dumps(security, indent=1) + "\n", encoding="utf-8")
    injection = run_injection(ret_cfg.get("llm", "stub")) if sec_cfg.get("injection", True) else None
    summary = summarize(retrieval, security, injection)
    manifest["seconds"] = round(time.time() - t0, 1)
    violations = None
    if a.gates:
        release = json.loads(Path(a.release).read_text()) if a.release and Path(a.release).exists() else None
        violations = check_gates(summary, tomllib.loads(Path(a.gates).read_text()), release)
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    (out / "report.md").write_text(report(summary, manifest, security, violations), encoding="utf-8")
    print(report(summary, manifest, security, violations))
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
