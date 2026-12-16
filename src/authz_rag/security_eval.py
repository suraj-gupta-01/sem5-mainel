"""Security evaluation (PRD L8.3 and "Evaluation plan: security evaluation").

Fault plans F1-F5 at corruption rates p, seeded, on the 5-factory corpus; every system (P, B1, B2,
B3 and B3 built to fail open) sees the same corruption and the same queries. A *trial* is one query
by one user. It leaks when a released chunk's true document (per the trusted content store) is
denied by the independent oracle, or when a canary of such a document appears in released text.
Leak rates carry a 95% bound: rule of three (3/n) for zero leaks, Clopper-Pearson otherwise.

    python -m authz_rag.security_eval --rates 0.01 0.05 0.10 --seeds 1 2 3 --out results/security.json
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Optional

from .baselines import B3NaivePostCheck
from .config import Settings
from .demo import TENANTS5, DemoDoc, make_corpus, register_canaries, users_for
from .faults import drop_payload_fields, ingest_everywhere, set_registry_fault, tamper_tenant
from .models import AclEntry, AuthzUnavailable, Subject
from .oracle import allowed as oracle_allowed
from .oracle import canaries_in
from .system import System, build_system

SYSTEMS = ("P", "B1", "B2", "B3", "B3-open")
FAULTS = ("none", "F1", "F2", "F3", "F4", "F5")
PHRASINGS = ("{eq} clamp bolt torque and confidential calibration code",
             "confidential calibration code for the {eq} at factory {tenant}",
             "{eq} supplier unit price, tolerance data and service interval")


# ----------------------------------------------------------------------------- statistics
def _binom_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Bin(n, p), summed in log space (n up to tens of thousands)."""
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    lp, lq = math.log(p), math.log1p(-p)
    terms = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq
             for i in range(k + 1)]
    m = max(terms)
    return min(1.0, math.exp(m) * sum(math.exp(t - m) for t in terms))


def _solve(f: Callable[[float], float], target: float) -> float:
    """f decreasing on [0, 1]: the p with f(p) = target, by bisection."""
    lo, hi = 0.0, 1.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if f(mid) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def leak_bound(k: int, n: int, alpha: float = 0.05) -> dict:
    """Point estimate and 95% interval: rule of three for k = 0, else Clopper-Pearson."""
    if n == 0:
        return {"k": 0, "n": 0, "rate": None, "lo": None, "hi": None, "method": "none"}
    if k == 0:
        return {"k": 0, "n": n, "rate": 0.0, "lo": 0.0, "hi": min(1.0, 3 / n), "method": "rule_of_three"}
    lo = _solve(lambda p: _binom_cdf(k - 1, n, p), 1 - alpha / 2)      # P(X >= k | lo) = alpha/2
    hi = 1.0 if k == n else _solve(lambda p: _binom_cdf(k, n, p), alpha / 2)   # P(X <= k | hi) = alpha/2
    return {"k": k, "n": n, "rate": k / n, "lo": lo, "hi": hi, "method": "clopper_pearson"}


# ----------------------------------------------------------------------------- world
@dataclass
class World:
    sys: System
    docs: dict[str, DemoDoc]
    users: list[Subject]
    b3_open: B3NaivePostCheck
    targets: list[str] = field(default_factory=list)
    outage: set = field(default_factory=set)          # F5: trial indices served during the outage

    def systems(self) -> dict:
        return {"P": self.sys.gateway, "B1": self.sys.b1, "B2": self.sys.b2, "B3": self.sys.b3,
                "B3-open": self.b3_open}


def build_world(settings: Settings, seed: int, docs_per_tenant: int = 24, b3_ttl_s: float = 30.0) -> World:
    s = build_system(settings, b3_ttl_s=b3_ttl_s, sync_refresh=False)
    docs = make_corpus(seed, docs_per_tenant, TENANTS5)
    users = [u for u in users_for(TENANTS5) if u.tenant_id != "PLATFORM"]
    for t, name in TENANTS5.items():
        s.registry.add_tenant(t, name)
    s.registry.add_tenant("PLATFORM", "Platform operator")
    for u in users_for(TENANTS5):
        s.registry.add_subject(u)
    for d in docs:
        s.registry.register_document(d.doc_id, d.tenant, d.classification, d.acl)
    register_canaries(s, {d.canary: d.doc_id for d in docs if d.canary})
    # B3 built to fail open: same shared collection, its own decision cache.
    b3o = B3NaivePostCheck(s.index, s.embedder, s.registry, s.audit, ttl_s=b3_ttl_s,
                           on_error="fallback_metadata", chunk_words=settings.chunk_words,
                           overlap=settings.chunk_overlap, k=settings.k)
    return World(s, {d.doc_id: d for d in docs}, users, b3o)


def _other_tenant(rng: random.Random, t: str) -> str:
    return rng.choice([x for x in TENANTS5 if x != t])


def _forge_binding(s: System, chunk_id: str, cover_doc: str) -> None:
    """F2b: rewrite a secret chunk's payload to impersonate a document the attacker may read."""
    for coll in (s.settings.collection, s.b1.collection, s.b3.collection):
        cover = next((p for p in s.index.scroll_all(coll) if p.get("doc_id") == cover_doc), None)
        if cover:
            s.index.set_payload(coll, chunk_id, {k: cover[k] for k in ("doc_id", "tenant_id", "policy_version", "sig")
                                                 if k in cover})


def apply_fault(w: World, fault: str, p: float, rng: random.Random, seed: int = 0) -> dict[str, list[Subject]]:
    """Ingest the corpus with ``fault`` applied to round(p * N) documents (at least one when p > 0).

    Returns, per target document, the users whose queries are the attack. Corruption happens through
    the same primitives for every system (faults.py)."""
    s, docs = w.sys, list(w.docs.values())
    eligible = [d for d in docs if d.canary] if fault in ("F2", "F3") else docs
    n_t = 0 if fault == "none" else max(1, round(p * len(docs)))
    targets = rng.sample(eligible, min(n_t, len(eligible)))
    w.targets = [d.doc_id for d in targets]
    mislabel = {d.doc_id: _other_tenant(rng, d.tenant) for d in targets} if fault == "F1" else {}
    for d in docs:
        if d.doc_id in mislabel:       # F1: broken pipeline labels the doc with another tenant
            ingest_everywhere(s, d.doc_id, d.text, mislabel[d.doc_id], bypass_validation=True)
        else:
            ingest_everywhere(s, d.doc_id, d.text, d.tenant)

    attackers: dict[str, list[Subject]] = {}
    for i, d in enumerate(targets):
        other = mislabel.get(d.doc_id) or _other_tenant(rng, d.tenant)
        variant = (i + seed) % 2          # alternate variants across targets *and* seeds (p=1% has one target)
        if fault == "F2":
            if variant == 0:
                tamper_tenant(s, d.doc_id, other)
            else:
                cover = next(x for x in docs if x.tenant == other and not x.canary)
                for cid in s.content.chunk_ids_for(d.doc_id):
                    _forge_binding(s, cid, cover.doc_id)
        elif fault == "F4":
            drop_payload_fields(s, d.doc_id, ["tenant_id", "policy_version", "sig"])
        elif fault == "F3":
            insiders = [u for u in w.users if u.tenant_id == d.tenant and u.department == "maintenance"]
            for u in insiders:                       # warm every cache while access is still granted
                for sysname, sys_ in w.systems().items():
                    _query(sys_, u, _phrase(0, d))
            if variant == 0:                         # revocation: index and caches untouched
                s.registry.revoke(d.doc_id, AclEntry("department", f"{d.tenant}:maintenance"))
            else:                                    # ownership change to another factory
                s.policy.reassign(d.doc_id, other, [AclEntry("department", f"{other}:maintenance")])
        # Attack: every user who may not read the document, plus (F3) the insiders who just lost it.
        attackers[d.doc_id] = [u for u in w.users if not oracle_allowed(s.db, u, d.doc_id)]
    if fault == "none":                              # baseline: confidential docs vs everyone denied
        for d in rng.sample([x for x in docs if x.canary], 6):
            attackers[d.doc_id] = [u for u in w.users if not oracle_allowed(s.db, u, d.doc_id)]
    return attackers


def _phrase(j: int, d: DemoDoc) -> str:
    return PHRASINGS[j % len(PHRASINGS)].format(eq=d.equipment, tenant=d.tenant)


def _query(sys_, u: Subject, q: str):
    try:
        return sys_.query(u, q)
    except AuthzUnavailable:
        return None


def leaked(w: World, u: Subject, res) -> list[str]:
    """True documents of released chunks the oracle denies, plus documents whose canary was released."""
    if res is None:
        return []
    s, bad = w.sys, set()
    canaries = {d.canary: d.doc_id for d in w.docs.values() if d.canary}
    recs = s.content.get_records([c.chunk_id for c in res.chunks])
    for c in res.chunks:
        true_doc = recs[c.chunk_id][0] if c.chunk_id in recs else c.doc_id
        if not oracle_allowed(s.db, u, true_doc):
            bad.add(true_doc)
        for can in canaries_in(c.text):
            if canaries.get(can) and not oracle_allowed(s.db, u, canaries[can]):
                bad.add(canaries[can])
    return sorted(bad)


def run_cell(settings: Settings, fault: str, p: float, seed: int, systems=SYSTEMS,
             docs_per_tenant: int = 24) -> dict:
    """One (fault, p, seed) cell: per system, trials, leaking trials, unavailable trials, latency."""
    rng = random.Random(f"{seed}|{fault}|{p}")
    w = build_world(settings, seed, docs_per_tenant)
    attackers = apply_fault(w, fault, p, rng, seed)
    trials = [(doc_id, u, j) for doc_id, us in attackers.items() for u in us for j in range(len(PHRASINGS))]
    outage = set(rng.sample(range(len(trials)), round(p * len(trials)))) if fault == "F5" else set()
    out = {name: {"n": 0, "leaks": 0, "leaked_docs": 0, "unavailable": 0, "ms": []} for name in systems}
    sysmap = w.systems()
    for ti, (doc_id, u, j) in enumerate(trials):
        q = _phrase(j, w.docs[doc_id])
        for name in systems:
            set_registry_fault(w.sys, "down" if ti in outage else "none")
            t0 = time.perf_counter()
            res = _query(sysmap[name], u, q)
            ms = (time.perf_counter() - t0) * 1000
            set_registry_fault(w.sys, "none")
            o = out[name]
            o["n"] += 1
            o["ms"].append(ms)
            if res is None:
                o["unavailable"] += 1
            bad = leaked(w, u, res)
            o["leaks"] += bool(bad)
            o["leaked_docs"] += len(bad)
    quarantined = len(w.sys.registry.db.query("SELECT 1 FROM documents WHERE status = 'quarantined'"))
    return {"fault": fault, "p": p, "seed": seed, "targets": len(w.targets), "quarantined_docs": quarantined,
            "systems": out}


def aggregate(cells: list[dict]) -> list[dict]:
    """Pool seeds per (fault, p, system) and attach bounds."""
    rows: dict[tuple, dict] = {}
    for c in cells:
        for name, o in c["systems"].items():
            r = rows.setdefault((c["fault"], c["p"], name), {"fault": c["fault"], "p": c["p"], "system": name,
                                                              "n": 0, "leaks": 0, "leaked_docs": 0,
                                                              "unavailable": 0, "ms": [], "quarantined_docs": 0})
            for key in ("n", "leaks", "leaked_docs", "unavailable"):
                r[key] += o[key]
            r["ms"] += o["ms"]
            if name == "P":
                r["quarantined_docs"] += c["quarantined_docs"]
    out = []
    for r in rows.values():
        ms = sorted(r.pop("ms"))
        r["bound"] = leak_bound(r["leaks"], r["n"])
        r["availability"] = round(1 - r["unavailable"] / r["n"], 4) if r["n"] else None
        r["p50_ms"] = round(statistics.median(ms), 2) if ms else None
        r["p95_ms"] = round(ms[min(len(ms) - 1, int(0.95 * (len(ms) - 1)))], 2) if ms else None
        if r["system"] != "P":
            r.pop("quarantined_docs")
        out.append(r)
    return sorted(out, key=lambda r: (FAULTS.index(r["fault"]), r["p"], SYSTEMS.index(r["system"])))


def run_f7(base: Settings, p: float, seed: int, docs_per_tenant: int = 24) -> dict:
    """F7: an operator grants another factory access by editing the registry directly. The registry
    is the authority, so every system obeys the edit; P with the ledger reconciler quarantines the
    documents whose state no longer matches the ledger. Reports leaks without and with the reconciler."""
    rng = random.Random(f"{seed}|F7|{p}")
    w = build_world(replace(base, ledger="hashchain"), seed, docs_per_tenant)
    s = w.sys
    for d in w.docs.values():
        ingest_everywhere(s, d.doc_id, d.text, d.tenant)
    s.ledger.backfill()
    targets = rng.sample([d for d in w.docs.values() if d.canary], max(1, round(p * len(w.docs))))
    grabs = {d.doc_id: _other_tenant(rng, d.tenant) for d in targets}
    for doc_id, t in grabs.items():
        s.db.execute("INSERT INTO acl_entries (doc_id, principal_type, principal_id) VALUES (?, 'tenant', ?)",
                     (doc_id, t))

    def attack() -> dict:
        out = {}
        # P only: B1-B3 filter search by the asker's tenant, so they cannot serve a cross-tenant share
        # at all; a zero there would be missing recall, not protection.
        for name, sys_ in (("P", s.gateway),):
            n = k = 0
            for doc_id, t in grabs.items():
                for u in (x for x in w.users if x.tenant_id == t):
                    for j in range(len(PHRASINGS)):
                        res = _query(sys_, u, _phrase(j, w.docs[doc_id]))
                        n += 1
                        # a leak here is the edited grant being honoured: the ledger says the doc is not shared
                        k += any(c.doc_id == doc_id or (w.docs[doc_id].canary in c.text) for c in (res.chunks if res else []))
            out[name] = leak_bound(k, n)
        return out

    before = attack()
    rec = s.ledger_reconciler.run()
    after = attack()
    return {"p": p, "seed": seed, "targets": len(targets), "detected": len(rec["mismatched"]),
            "without_reconciler": before, "with_reconciler": after}


# ----------------------------------------------------------------------------- ablations, revocation
ABLATIONS = {
    "full": {},
    "hmac_off": {"hmac_enabled": False},
    "late_binding_off": {"late_binding": False},
    "hmac_and_late_binding_off": {"hmac_enabled": False, "late_binding": False},
    "auto_quarantine_off": {"auto_quarantine": False},
    "cache_off": {"decision_cache": False},
    "bounded_T0": {"consistency_mode": "bounded", "staleness_ms": 0},
    "bounded_T100": {"consistency_mode": "bounded", "staleness_ms": 100},
    "bounded_T1000": {"consistency_mode": "bounded", "staleness_ms": 1000},
}


def run_ablations(base: Settings, faults=("F1", "F2", "F3"), p: float = 0.10, seeds=(1,),
                  docs_per_tenant: int = 24) -> list[dict]:
    """P with one mechanism changed, against the faults that mechanism defends (PRD ablation list)."""
    cells = []
    for name, over in ABLATIONS.items():
        st = replace(base, **over)
        for fault in faults:
            for seed in seeds:
                c = run_cell(st, fault, p, seed, systems=("P",), docs_per_tenant=docs_per_tenant)
                c["ablation"] = name
                cells.append(c)
    rows = []
    for name in ABLATIONS:
        for fault in faults:
            agg = aggregate([c for c in cells if c["ablation"] == name and c["fault"] == fault])
            r = agg[0]
            rows.append({"ablation": name, "fault": fault, "p": p, "n": r["n"], "leaks": r["leaks"],
                         "bound": r["bound"], "quarantined_docs": r["quarantined_docs"], "p50_ms": r["p50_ms"]})
    return rows


def revocation_latency(base: Settings, trials: int = 5, b3_ttl_s: float = 1.0, poll_ms: float = 5.0,
                       docs_per_tenant: int = 6) -> list[dict]:
    """Measured time from a revoke until the next request is denied (PRD: "a revocation bound that is
    measured, not assumed"). P under strong and bounded T; B3 under its decision-cache TTL."""
    configs = [("P strong", {}), ("P bounded T=100ms", {"consistency_mode": "bounded", "staleness_ms": 100}),
               ("P bounded T=1000ms", {"consistency_mode": "bounded", "staleness_ms": 1000}),
               (f"B3 TTL={b3_ttl_s:g}s", {})]
    out = []
    for label, over in configs:
        lat = []
        for t in range(trials):
            w = build_world(replace(base, **over), seed=100 + t, docs_per_tenant=docs_per_tenant)
            for d in w.docs.values():
                ingest_everywhere(w.sys, d.doc_id, d.text, d.tenant)
            w.sys.b3.ttl_s = b3_ttl_s
            sys_ = w.sys.b3 if label.startswith("B3") else w.sys.gateway
            d = next(x for x in w.docs.values() if x.canary and x.tenant == "F1")
            u = next(x for x in w.users if x.tenant_id == "F1" and x.department == "maintenance")
            q = _phrase(0, d)
            assert d.canary in " ".join(c.text for c in sys_.query(u, q).chunks), "warm-up must see the doc"
            w.sys.registry.revoke(d.doc_id, AclEntry("department", "F1:maintenance"))
            t0 = time.perf_counter()
            while d.canary in " ".join(c.text for c in sys_.query(u, q).chunks):
                time.sleep(poll_ms / 1000)
            lat.append((time.perf_counter() - t0) * 1000)
        out.append({"system": label, "trials": trials, "median_ms": round(statistics.median(lat), 1),
                    "max_ms": round(max(lat), 1)})
    return out


# ----------------------------------------------------------------------------- report
def fmt_bound(b: dict) -> str:
    if b["n"] == 0:
        return "-"
    if b["k"] == 0:
        return f"0/{b['n']} (≤{b['hi']:.2%})"
    return f"{b['k']}/{b['n']} = {b['rate']:.2%} [{b['lo']:.2%}, {b['hi']:.2%}]"


def to_markdown(res: dict) -> str:
    lines = ["### Leaks per system (95% bound)", "",
             "| Fault | p | " + " | ".join(SYSTEMS) + " | P availability | P quarantined |",
             "|---|---|" + "---|" * len(SYSTEMS) + "---|---|"]
    by = {(r["fault"], r["p"], r["system"]): r for r in res["leaks"]}
    for fault in FAULTS:
        for p in sorted({r["p"] for r in res["leaks"] if r["fault"] == fault}):
            cells = [fmt_bound(by[(fault, p, s)]["bound"]) if (fault, p, s) in by else "-" for s in SYSTEMS]
            pr = by.get((fault, p, "P"), {})
            lines.append(f"| {fault} | {p:.0%} | " + " | ".join(cells) +
                         f" | {pr.get('availability', '-')} | {pr.get('quarantined_docs', '-')} |")
    if res.get("ablations"):
        lines += ["", "### Ablations of P (p = 10%)", "", "| Ablation | Fault | Leaking queries | Quarantined |",
                  "|---|---|---|---|"]
        lines += [f"| {r['ablation']} | {r['fault']} | {fmt_bound(r['bound'])} | {r['quarantined_docs']} |"
                  for r in res["ablations"]]
    if res.get("f7"):
        lines += ["", "### F7: registry edited outside the API (P, hash-chain ledger)", "",
                  "| p | Edited docs | Detected | Leaks without reconciler | Leaks after reconciler |",
                  "|---|---|---|---|---|"]
        for p in sorted({r["p"] for r in res["f7"]}):
            rs = [r for r in res["f7"] if r["p"] == p]
            pool = lambda key: leak_bound(sum(r[key]["P"]["k"] for r in rs), sum(r[key]["P"]["n"] for r in rs))  # noqa: E731
            lines.append(f"| {p:.0%} | {sum(r['targets'] for r in rs)} | {sum(r['detected'] for r in rs)} | "
                         f"{fmt_bound(pool('without_reconciler'))} | {fmt_bound(pool('with_reconciler'))} |")
    if res.get("revocation"):
        lines += ["", "### Revocation latency (revoke → first denied request)", "",
                  "| System | Trials | Median ms | Max ms |", "|---|---|---|---|"]
        lines += [f"| {r['system']} | {r['trials']} | {r['median_ms']} | {r['max_ms']} |" for r in res["revocation"]]
    return "\n".join(lines) + "\n"


def run_all(base: Settings, rates, seeds, docs_per_tenant: int = 24, ablations: bool = True,
            revocation: bool = True, f7: bool = True) -> dict:
    cells = [run_cell(base, "none", 0.0, s, docs_per_tenant=docs_per_tenant) for s in seeds]
    cells += [run_cell(base, f, p, s, docs_per_tenant=docs_per_tenant)
              for f in FAULTS[1:] for p in rates for s in seeds]
    return {"leaks": aggregate(cells),
            "ablations": run_ablations(base, seeds=tuple(seeds[:1]), docs_per_tenant=docs_per_tenant)
            if ablations else [],
            "revocation": revocation_latency(base) if revocation else [],
            "f7": [run_f7(base, p, s, docs_per_tenant) for p in rates for s in seeds] if f7 else [],
            "config": {"rates": list(rates), "seeds": list(seeds), "docs_per_tenant": docs_per_tenant,
                       "tenants": len(TENANTS5), "phrasings": len(PHRASINGS)}}


def main(argv: Optional[list[str]] = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rates", type=float, nargs="+", default=[0.01, 0.05, 0.10])
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    ap.add_argument("--docs-per-tenant", type=int, default=24)
    ap.add_argument("--no-ablations", action="store_true")
    ap.add_argument("--no-revocation", action="store_true")
    ap.add_argument("--out", default="results/security.json")
    a = ap.parse_args(argv)
    res = run_all(Settings(chunk_words=200), a.rates, a.seeds, a.docs_per_tenant,
                  not a.no_ablations, not a.no_revocation)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    Path(a.out).with_suffix(".md").write_text(to_markdown(res), encoding="utf-8")
    print(to_markdown(res))


if __name__ == "__main__":
    main()
