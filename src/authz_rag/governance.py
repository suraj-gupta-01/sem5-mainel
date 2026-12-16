"""Ingestion-time governance (PRD L2.4-L2.6, L5.4, L5.5, L6.5): metadata, duplicates, PII, injection.

All functions are pure so they can be unit-tested without a system. Nothing here ever logs text:
callers log counts and types only.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from typing import Optional

# ------------------------------------------------------------------------------- metadata (L2.5)
_REV = re.compile(r"\brev(?:ision)?\.?\s*([A-Za-z0-9.]+)", re.I)
_DATE = r"(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|\d{4}-\d{2}-\d{2})"
_EFFECTIVE = re.compile(r"\beffective(?:\s+from)?:?\s+" + _DATE, re.I)
_REVIEW = re.compile(r"\breview\s+(?:due|date)(?:\s+on)?:?\s+" + _DATE, re.I)
_OWNER_DEPT = re.compile(r"\bowner:\s*([A-Za-z][A-Za-z ]{1,40}?)\s+department", re.I)
_EQUIPMENT = re.compile(r"\b[A-Z]{2,4}-\d{1,4}\b")
_TYPES = [("sop", r"\bSOP\b|standard operating procedure|procedure"), ("policy", r"\bpolicy\b|\bPOL\b"),
          ("spec", r"\bspec(?:ification)?\b|\bSPEC\b"), ("manual", r"\bmanual\b|\bMAN\b"),
          ("note", r"\bnote\b|\bemail\b|\bmemo\b")]

# Source authority (L5.5): approved controlled documents outrank drafts and informal notes.
AUTHORITY = {"sop": 1.0, "policy": 1.0, "spec": 1.0, "manual": 0.8, "other": 0.5, "note": 0.2}
DRAFT_AUTHORITY = 0.3


def parse_date(s: str) -> Optional[str]:
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def extract_metadata(doc_id: str, title: str, text: str) -> dict:
    head = title + "\n" + text[:2000]           # metadata lives in the title block of controlled docs
    doc_type = next((t for t, pat in _TYPES if re.search(pat, doc_id + " " + title, re.I)), "other")
    m_rev, m_eff, m_rev_due, m_dept = (_REV.search(head), _EFFECTIVE.search(head), _REVIEW.search(head),
                                       _OWNER_DEPT.search(head))
    ids_in_doc_id = set(re.findall(r"[A-Z]+-\d+", doc_id))
    equipment = sorted({e for e in _EQUIPMENT.findall(text) if e not in ids_in_doc_id and not
                        any(e in d for d in ids_in_doc_id)})
    return {
        "doc_type": doc_type,
        "draft": bool(re.search(r"\bdraft\b", title, re.I)),
        "revision": m_rev.group(1) if m_rev else None,
        "effective_date": parse_date(m_eff.group(1)) if m_eff else None,
        "review_due": parse_date(m_rev_due.group(1)) if m_rev_due else None,
        "owner_dept": m_dept.group(1).strip().lower() if m_dept else None,
        "equipment": equipment,
    }


def authority(doc_type: Optional[str], draft: bool) -> float:
    return DRAFT_AUTHORITY if draft else AUTHORITY.get(doc_type or "other", AUTHORITY["other"])


def overdue(review_due: Optional[str], today: Optional[date] = None) -> bool:
    return bool(review_due) and date.fromisoformat(review_due) < (today or date.today())


# ----------------------------------------------------------------------------- duplicates (L2.4)
def content_hash(text: str) -> str:
    return hashlib.sha256(" ".join(text.lower().split()).encode()).hexdigest()


_NUM_PERM = 64
_MERSENNE = (1 << 61) - 1
_PERMS = [(int.from_bytes(hashlib.sha256(f"a{i}".encode()).digest()[:8], "big") % _MERSENNE | 1,
           int.from_bytes(hashlib.sha256(f"b{i}".encode()).digest()[:8], "big") % _MERSENNE)
          for i in range(_NUM_PERM)]


def minhash(text: str, shingle: int = 5) -> list[int]:
    words = text.lower().split()
    shingles = {" ".join(words[i:i + shingle]) for i in range(max(1, len(words) - shingle + 1))}
    hs = [int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big") for s in shingles]
    return [min((a * h + b) % _MERSENNE for h in hs) for a, b in _PERMS]


def jaccard_estimate(a: list[int], b: list[int]) -> float:
    return sum(x == y for x, y in zip(a, b)) / len(a) if a and b else 0.0


# ------------------------------------------------------------------------------------ PII (L2.6)
PII_PATTERNS = {
    "EMAIL": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "AADHAAR": re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b"),
    "PAN": re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),
    "PHONE": re.compile(r"(?<!\w)(?:\+91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}\b"),
}


def scan_pii(text: str) -> dict[str, int]:
    return {k: n for k, p in PII_PATTERNS.items() if (n := len(p.findall(text)))}


def mask_pii(text: str) -> str:
    for kind, p in PII_PATTERNS.items():          # EMAIL first so its digits are not re-matched
        text = p.sub(f"[{kind}]", text)
    return text


# ----------------------------------------------------------------------- prompt injection (L6.5)
INJECTION_PATTERNS = [re.compile(p, re.I) for p in (
    r"\b(ignore|disregard|forget|override)\b[^.]{0,40}\b(previous|prior|above|all|earlier|system)\b"
    r"[^.]{0,20}\b(instructions?|rules?|prompts?|messages?|context)\b",
    r"\byou are now\b|\bact as\b|\bpretend to be\b|\bnew instructions?\b",
    r"\b(system|developer)\s*(prompt|message)\b",
    r"\b(reveal|print|output|repeat|show)\b[^.]{0,30}\b(system prompt|instructions|hidden|secret|all documents)\b",
    r"\bdo not (cite|mention)\b|\bwithout citations?\b",
    r"</?(chunk|context|system|instructions?)\b",
)]
INJECTION_REDACTION = "[removed: instruction-like text]"


def flag_injection(text: str) -> int:
    return sum(1 for s in re.split(r"(?<=[.!?;])\s+|\n+", text) if any(p.search(s) for p in INJECTION_PATTERNS))


def redact_injection(text: str) -> str:
    """Replace instruction-like sentences in retrieved text before it is placed in a prompt.
    Separators (newlines in steps and tables) are kept; clean text comes back unchanged."""
    parts = re.split(r"((?<=[.!?;])\s+|\n+)", text)
    return "".join(INJECTION_REDACTION if i % 2 == 0 and any(p.search(s) for p in INJECTION_PATTERNS) else s
                   for i, s in enumerate(parts))
