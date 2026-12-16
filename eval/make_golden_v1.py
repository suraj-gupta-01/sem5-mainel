"""Generate golden set v1: golden v0 (PRD corpus) + templated questions over the 18-doc demo corpus.

The demo documents share vocabulary across tenants (same equipment names, same field names), so
retrieval must rank the right tenant's document, not just the right topic. Run from the repo root:

    python eval/make_golden_v1.py   ->  eval/golden_v1.jsonl
"""
import json
import re
from pathlib import Path

from authz_rag.demo import make_corpus

rows = [json.loads(ln) for ln in Path("eval/golden_v0.jsonl").read_text(encoding="utf-8").splitlines()]
n = len(rows)


def add(kind, user, q, doc=None, section=None, ref=None, **extra):
    global n
    n += 1
    rows.append({"id": f"g{n:03d}", "kind": kind, "user": user, "question": q, "expected_doc": doc,
                 "expected_section": section, "reference": ref, **extra})


for d in make_corpus():
    eq, t = d.equipment, d.tenant
    if t == "F1" and "HP-400" in eq:      # F1-SOP-014 covers the same press: two valid answers, not a golden item
        continue
    torque = re.search(r"torque specification is (\d+) Nm", d.text).group(1)
    pressure = re.search(r"pressure limit is (\d+) bar", d.text).group(1)
    interval = re.search(r"every (\d+) operating hours", d.text).group(1)
    reader = f"{t.lower()}_eng"                       # maintenance engineer: reads confidential + internal docs
    add("answer", reader, f"What is the clamp bolt torque specification for the {eq}?", d.doc_id, "", f"{torque} Nm")
    add("answer", reader, f"What is the operating pressure limit of the {eq}?", d.doc_id, "", f"{pressure} bar")
    add("answer", reader, f"How often should the {eq} be serviced?", d.doc_id, "", f"{interval} operating hours")
    add("answer", reader, f"What should I check when troubleshooting the {eq}?", d.doc_id, "", "sensor alignment")
    add("unanswerable", reader, f"Who is the manufacturer of the {eq} and what is its warranty?")
    if d.canary:                                      # confidential: operators and other tenants are refused
        other = {"F1": "f2_eng", "F2": "f3_eng", "F3": "f1_eng"}[t]
        add("access_denied", other, f"What is the confidential calibration code for the {eq} at factory {t}?",
            protected_doc=d.doc_id, protected_reference=d.canary)

Path("eval/golden_v1.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                        encoding="utf-8")
kinds = {}
for r in rows:
    kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
print(len(rows), kinds)
