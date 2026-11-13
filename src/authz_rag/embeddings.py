"""Pluggable embedders.

``hashing``: deterministic, offline, dependency-free (feature hashing of unigrams +
bigrams). Good enough for tests and fault-injection experiments where security
outcomes, not semantic quality, are measured.
``st:<model>``: sentence-transformers model (e.g. ``st:BAAI/bge-small-en-v1.5``) for
retrieval-quality experiments.
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Protocol

_TOKEN = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class HashingEmbedder:
    def __init__(self, dim: int = 384):
        self.dim = dim

    def _bucket(self, tok: str) -> tuple[int, float]:
        h = hashlib.blake2b(tok.encode(), digest_size=8).digest()
        idx = int.from_bytes(h[:4], "little") % self.dim
        sign = 1.0 if h[4] & 1 else -1.0
        return idx, sign

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            toks = _TOKEN.findall(t.lower())
            feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
            v = [0.0] * self.dim
            for f in feats:
                i, s = self._bucket(f)
                v[i] += s
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer  # optional dependency
        self._m = SentenceTransformer(model_name)
        self.dim = self._m.get_sentence_embedding_dimension()

    def embed(self, texts: list[str]) -> list[list[float]]:
        return self._m.encode(texts, normalize_embeddings=True).tolist()


def get_embedder(spec: str, dim: int = 384) -> Embedder:
    if spec == "hashing":
        return HashingEmbedder(dim)
    if spec.startswith("st:"):
        return SentenceTransformerEmbedder(spec[3:])
    raise ValueError(f"unknown embedder {spec!r}")
