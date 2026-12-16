"""BM25 as Qdrant sparse vectors (PRD L3.7, L4.1).

Document vectors carry BM25's saturated term frequency; Qdrant's IDF modifier multiplies in the
inverse document frequency at query time, so the score is BM25 without a separate keyword index.
Only hashed token ids and weights are stored, never text (L3.5).
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter

from qdrant_client import models as qm

K1, B, AVGDL = 1.2, 0.75, 60.0        # AVGDL fixed so a document's vector never changes when others are added
_TOKEN = re.compile(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*")
_STOP = frozenset("a an the is are was were be been of for to in on at by with and or what which who how do "
                  "does i we our my your this that it its there their when where why can should must if as "
                  "from into than then".split())


def tokens(text: str) -> list[str]:
    toks = _TOKEN.findall(text.lower())
    out = [t for t in toks if t not in _STOP]
    for t in toks:                       # "hp-400" also matches "hp" and "400"
        if "-" in t or "." in t:
            out += [p for p in re.split(r"[.\-]", t) if p and p not in _STOP]
    return out


def _tid(tok: str) -> int:
    return int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=4).digest(), "little")


def bm25_doc_vector(text: str) -> qm.SparseVector:
    toks = tokens(text)
    dl = len(toks) or 1
    tf = Counter(_tid(t) for t in toks)
    norm = K1 * (1 - B + B * dl / AVGDL)
    items = sorted((i, n * (K1 + 1) / (n + norm)) for i, n in tf.items())
    return qm.SparseVector(indices=[i for i, _ in items], values=[v for _, v in items])


def bm25_query_vector(text: str) -> qm.SparseVector:
    ids = sorted({_tid(t) for t in tokens(text)})
    return qm.SparseVector(indices=ids, values=[1.0] * len(ids))


def rrf(rankings: list[list[str]], k: int = 60) -> dict[str, float]:
    """Reciprocal rank fusion over lists of point ids."""
    out: dict[str, float] = {}
    for ranking in rankings:
        for r, pid in enumerate(ranking, 1):
            out[pid] = out.get(pid, 0.0) + 1.0 / (k + r)
    return out
