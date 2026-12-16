"""Generate golden set v2 (PRD L8.1: at least 150 questions, at least 20% unanswerable).

v1 plus, for each demo document, one more answerable question (lockout before servicing) and one
more unanswerable one (facts no document states). Run from the repo root:

    python eval/make_golden_v2.py   ->  eval/golden_v2.jsonl
"""
import json
from pathlib import Path

from authz_rag.demo import make_corpus

rows = [json.loads(ln) for ln in Path("eval/golden_v1.jsonl").read_text(encoding="utf-8").splitlines()]
n = len(rows)


def add(kind, user, q, doc=None, section=None, ref=None):
    global n
    n += 1
    rows.append({"id": f"g{n:03d}", "kind": kind, "user": user, "question": q, "expected_doc": doc,
                 "expected_section": section, "reference": ref})


for d in make_corpus():
    eq, t = d.equipment, d.tenant
    if t == "F1" and "HP-400" in eq:      # overlaps F1-SOP-014 (see v1)
        continue
    reader = f"{t.lower()}_eng"
    add("answer", reader, f"What must be done before servicing the {eq} at factory {t}?", d.doc_id, "",
        "lockout tagout")
    add("unanswerable", reader, f"What is the rated noise level in decibels of the {eq}?")

Path("eval/golden_v2.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                        encoding="utf-8")
kinds = {}
for r in rows:
    kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
print(len(rows), kinds, f"unanswerable {kinds['unanswerable'] / len(rows):.0%}")
