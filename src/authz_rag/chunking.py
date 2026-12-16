"""Structure-aware chunking, context headers and index build ids (PRD L3.1, L3.2, L3.4).

Split points, in order: headings, numbered SOP steps (one step = one chunk, so a citation can name
"§4"), tables (kept whole), then a token budget with overlap for long paragraphs or steps.
Tokens are approximated as words * 4/3, which is close enough for English BPE vocabularies.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Optional

from .parsing import Block, ParsedDoc


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    seq: int
    text: str
    section: str = ""
    page: Optional[int] = None

    def as_row(self) -> tuple:
        return (self.chunk_id, self.seq, self.text, self.section, self.page)


def _words_budget(max_tokens: int) -> int:
    return max(1, max_tokens * 3 // 4)


def _split_long(text: str, max_tokens: int, overlap: float) -> list[str]:
    words = text.split()
    size = _words_budget(max_tokens)
    if len(words) <= size:
        return [text]
    step = max(1, size - int(size * overlap))
    out = []
    for start in range(0, len(words), step):
        out.append(" ".join(words[start:start + size]))
        if start + size >= len(words):
            break
    return out


def chunk_document(doc_id: str, doc: ParsedDoc, max_tokens: int = 300, overlap: float = 0.15) -> list[Chunk]:
    path: list[tuple[int, str]] = []          # heading stack (level, text); the level-1 title is excluded
    units: list[tuple[str, str, Optional[int]]] = []   # (text, section, page)
    para: list[Block] = []

    def section(step: Optional[str] = None) -> str:
        s = " > ".join(t for lvl, t in path if lvl > 1)
        return f"{s} §{step}".strip() if step else s

    def flush_para() -> None:
        if para:
            text = " ".join(b.text for b in para)
            units.extend((t, section(), para[0].page) for t in _split_long(text, max_tokens, overlap))
            para.clear()

    for b in doc.blocks:
        if b.kind == "heading":
            flush_para()
            while path and path[-1][0] >= b.level:
                path.pop()
            path.append((b.level, b.text))
        elif b.kind == "step":
            flush_para()
            units.extend((t, section(b.step), b.page) for t in _split_long(b.text, max_tokens, overlap))
        elif b.kind == "table":
            flush_para()
            units.append((b.text, section(), b.page))      # tables are never split (L3.1)
        else:
            para.append(b)
            if len(" ".join(p.text for p in para).split()) >= _words_budget(max_tokens):
                flush_para()
    flush_para()
    return [Chunk(f"{doc_id}-c{i:03d}", i, t, s, p) for i, (t, s, p) in enumerate(units)]


def context_header(title: str, section: str, revision: Optional[str]) -> str:
    """Prepended to the chunk text before embedding only; the content store keeps the raw text (L3.2)."""
    parts = [title or ""] + ([section] if section else []) + ([f"rev {revision}"] if revision else [])
    return " | ".join(p for p in parts if p)


def index_build_id(chunker: dict, embedder: str, dim: int, corpus: list[tuple[str, str]]) -> str:
    """hash(corpus snapshot + chunker config + embedder version) (L3.4). corpus: [(chunk_id, text)]."""
    h = hashlib.sha256()
    h.update(json.dumps({"chunker": chunker, "embedder": embedder, "dim": dim}, sort_keys=True).encode())
    for cid, text in sorted(corpus):
        h.update(cid.encode() + b"\0" + hashlib.sha256(text.encode()).digest())
    return "ib-" + h.hexdigest()[:16]
