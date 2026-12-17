"""LLM adapters behind one interface (PRD L1.7). Swapped by ``Settings.llm_provider``.

* ``stub``   : deterministic extractive answerer, no network; used by tests, CI and the golden-set gate.
* ``groq``   : hosted, OpenAI-compatible API; key from the GROQ_API_KEY environment variable.
* ``ollama`` : local model through Ollama's OpenAI-compatible endpoint; zero per-query cost.

No tools are ever sent to the model (L6.5), and every call is stateless: the prompt carries the only
context the model sees.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional, Protocol

from .config import Settings

NOT_FOUND = "NOT_FOUND"


@dataclass
class Generation:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class Generator(Protocol):
    model: str

    def generate(self, system: str, user: str) -> Generation: ...

    def stream(self, system: str, user: str) -> Iterator[str]: ...


class OpenAICompatGenerator:
    def __init__(self, base_url: str, model: str, api_key: Optional[str], timeout_s: float):
        self.base_url, self.model, self.timeout_s = base_url.rstrip("/"), model, timeout_s
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def _body(self, system: str, user: str, stream: bool) -> dict:
        return {"model": self.model, "temperature": 0, "stream": stream,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}

    retries = 6

    def generate(self, system: str, user: str) -> Generation:
        import httpx
        for attempt in range(self.retries + 1):
            try:
                r = httpx.post(f"{self.base_url}/chat/completions", headers=self._headers,
                               json=self._body(system, user, False), timeout=self.timeout_s)
            except httpx.TransportError:                 # dropped connection, TLS EOF, timeout
                if attempt == self.retries:
                    raise
                time.sleep(min(2.0 ** attempt, 60.0))
                continue
            # Rate limits (429) and transient server errors: back off, honouring Retry-After.
            if r.status_code not in (429, 500, 502, 503, 504) or attempt == self.retries:
                break
            try:
                wait = float(r.headers.get("retry-after", ""))
            except ValueError:
                wait = 2.0 ** attempt
            time.sleep(min(wait, 60.0))
        r.raise_for_status()
        d = r.json()
        u = d.get("usage") or {}
        return Generation(d["choices"][0]["message"]["content"] or "",
                          u.get("prompt_tokens", 0), u.get("completion_tokens", 0))

    def stream(self, system: str, user: str) -> Iterator[str]:
        import httpx
        with httpx.stream("POST", f"{self.base_url}/chat/completions", headers=self._headers,
                          json=self._body(system, user, True), timeout=self.timeout_s) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                delta = json.loads(line[6:])["choices"][0].get("delta", {}).get("content")
                if delta:
                    yield delta


_WORD = re.compile(r"[a-z0-9][a-z0-9.\-]*")
_STOP = set("a an the is are was were be of for to in on at by with and or what which who how do does i "
            "use we our my your this that it its there their when where why can should must".split())
_CHUNK = re.compile(r'<chunk id="([^"]+)" title="([^"]*)"[^>]*>\n(.*?)\n</chunk>', re.S)


def _content_words(s: str) -> set[str]:
    return {w.strip(".-") for w in _WORD.findall(s.lower())} - _STOP - {""}


def faithfulness(answer: str, sources: dict[str, str]) -> float:
    """Lexical proxy for RAGAS faithfulness: share of the answer's content words (citation tags
    removed) that occur in the cited chunks. It cannot see paraphrase, so a real-LLM run needs an
    LLM judge as well (NOT_DONE)."""
    words = _content_words(re.sub(r"\[[^\]]+\]", " ", answer))
    if not words:
        return 1.0
    support = set().union(*(_content_words(t) for t in sources.values())) if sources else set()
    return len(words & support) / len(words)


class StubGenerator:
    """Extractive and deterministic: returns the excerpt sentence that best covers the question's
    content words, cited; NOT_FOUND when no sentence covers at least half of them."""
    model = "stub-extractive-v1"

    def generate(self, system: str, user: str) -> Generation:
        question = user.rsplit("Question:", 1)[-1].strip()
        q = _content_words(question)
        best, best_cov = None, 0.0
        for cid, title, text in _CHUNK.findall(user):
            # Words the title already matches pick the document, not the sentence: score the rest.
            qs = (q - _content_words(title)) or q
            for sent in re.split(r"(?<=[.;])\s+", text):
                cov = len(qs & _content_words(sent)) / len(qs) if qs else 0.0
                if cov > best_cov:
                    best, best_cov = (sent.strip(), cid), cov
        if best is None or best_cov < 0.5:
            return Generation(NOT_FOUND)
        return Generation(f"{best[0]} [{best[1]}]")

    def stream(self, system: str, user: str) -> Iterator[str]:
        for tok in re.split(r"(\s+)", self.generate(system, user).text):
            if tok:
                yield tok


def get_generator(s: Settings) -> Generator:
    if s.llm_provider == "stub":
        return StubGenerator()
    if s.llm_provider == "groq":
        key = os.environ.get("GROQ_API_KEY")
        if not key and os.environ.get("GROQ_API_KEY_FILE"):       # secret file, e.g. a Docker secret
            key = Path(os.environ["GROQ_API_KEY_FILE"]).read_text(encoding="utf-8").strip()
        if not key:
            raise ValueError("llm_provider='groq' needs GROQ_API_KEY or GROQ_API_KEY_FILE")
        return OpenAICompatGenerator(s.llm_base_url or "https://api.groq.com/openai/v1",
                                     s.llm_model or "openai/gpt-oss-120b", key, s.llm_timeout_s)
    if s.llm_provider == "ollama":
        return OpenAICompatGenerator(s.llm_base_url or "http://localhost:11434/v1",
                                     s.llm_model or "llama3.1:8b", None, s.llm_timeout_s)
    raise ValueError(f"unknown llm_provider {s.llm_provider!r}")
