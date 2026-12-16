"""Rerankers (PRD L4.2). They only ever see chunks the gateway already released.

* ``none``          : keep the gateway's fused retrieval order.
* ``ce:<model>``    : sentence-transformers CrossEncoder, e.g. ``ce:BAAI/bge-reranker-base`` (sigmoid scores
                      in [0, 1]); the source-authority feature is added on top (L5.5).
"""
from __future__ import annotations

from typing import Optional, Protocol


class Reranker(Protocol):
    name: str

    def scores(self, query: str, texts: list[str]) -> Optional[list[float]]: ...


class NoReranker:
    name = "none"

    def scores(self, query: str, texts: list[str]) -> Optional[list[float]]:
        return None                                   # None = keep retrieval order


class CrossEncoderReranker:
    def __init__(self, model: str):
        from sentence_transformers import CrossEncoder   # optional dependency (.[st])
        self.name = f"ce:{model}"
        self._m = CrossEncoder(model)

    def scores(self, query: str, texts: list[str]) -> Optional[list[float]]:
        return [float(x) for x in self._m.predict([(query, t) for t in texts])] if texts else []


def get_reranker(spec: str) -> Reranker:
    if spec == "none":
        return NoReranker()
    if spec.startswith("ce:"):
        return CrossEncoderReranker(spec[3:])
    raise ValueError(f"unknown reranker {spec!r}")
