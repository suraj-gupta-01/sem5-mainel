"""Runtime configuration. Every knob used by experiments/ablations lives here."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ConsistencyMode = Literal["strong", "bounded"]
DEV_SIGNING_SEED = b"dev-registry-signing-key-change-me"
DEV_TOKEN_KEY = b"dev-token-key-change-me"


@dataclass
class Settings:
    # storage
    db_path: str = ":memory:"            # SQLite file for registry/content/audit (":memory:" for tests)
    qdrant_location: str = ":memory:"    # ":memory:" or a directory path (Qdrant local mode)
    collection: str = "chunks"

    # embeddings
    embedder: str = "hashing"            # "hashing" | "st:<model-name>" (sentence-transformers)
    embed_dim: int = 384

    # chunking
    chunk_words: int = 120               # legacy word-window chunker (plain `ingest(text)`)
    chunk_overlap: int = 20
    chunk_tokens: int = 300              # structure-aware chunker (L3.1)
    chunk_overlap_pct: float = 0.15

    # retrieval (L4)
    k: int = 5
    overfetch: int = 3                   # k' = k * overfetch candidates before authorization
    overfetch_max: int = 64              # adaptive over-fetch cap, in multiples of k (L4.3)
    hybrid: bool = True                  # dense + BM25 sparse, fused by reciprocal rank fusion (L4.1)
    rrf_k: int = 60
    reranker: str = "none"               # "none" | "ce:<model>", e.g. "ce:BAAI/bge-reranker-base" (L4.2)
    rerank_pool: int = 20                # authorized chunks handed to the reranker
    authority_weight: float = 0.1        # source-authority feature added to the rerank score (L5.5)

    # observability (L7)
    otlp_endpoint: str = ""                        # e.g. http://jaeger:4318/v1/traces; empty = no export
    llm_cost_in_inr_per_1k: float = 0.0            # per 1k prompt tokens; 0 for local models
    llm_cost_out_inr_per_1k: float = 0.0

    # ledger (PRD section 7): "none" | "hashchain" | "fabric"
    ledger: str = "none"
    ledger_url: str = "http://localhost:8801"      # Fabric gateway service (ledger/fabric/gateway)

    # governance (L2.4)
    near_dup_jaccard: float = 0.9

    # generation (L1)
    llm_provider: str = "stub"           # "stub" | "groq" | "ollama"
    llm_model: str = ""                  # "" = provider default
    llm_base_url: str = ""
    llm_timeout_s: float = 30.0
    prompt_version: str = "answer-v1"    # file in authz_rag/prompts/
    refusal_min_score: float = 0.10      # top released score below this -> refusal (L1.5)

    # integrity layer switches (ablations)
    hmac_enabled: bool = True
    late_binding: bool = True            # text only from content store after ALLOW
    auto_quarantine: bool = True
    decision_cache: bool = True

    # consistency / revocation
    consistency_mode: ConsistencyMode = "strong"
    staleness_ms: int = 0                # T for bounded mode

    # environment: "dev" allows the default keys below; anything else refuses them (PRD L6.3)
    env: str = "dev"

    # secrets (dev defaults; deployments pass keys from a secrets manager)
    signing_seed: bytes = field(default=DEV_SIGNING_SEED)   # Ed25519 seed, held only by ingestion/recovery
    token_key: bytes = field(default=DEV_TOKEN_KEY)

    def __post_init__(self) -> None:
        if self.env != "dev" and (self.signing_seed == DEV_SIGNING_SEED or self.token_key == DEV_TOKEN_KEY):
            raise ValueError(f"default keys are not allowed in env={self.env!r}")
        if self.consistency_mode == "strong":
            self.staleness_ms = 0
        if self.k < 1 or self.overfetch < 1:
            raise ValueError("k and overfetch must be >= 1")


def settings_from_env(environ=None) -> Settings:
    """Build Settings from ``AUTHZ_RAG_<FIELD>`` variables. ``AUTHZ_RAG_<FIELD>_FILE`` reads the value
    from a file instead (Docker/Kubernetes secrets, a secrets-manager agent's mounted file), so keys
    never sit in the environment or the compose file (L6.3)."""
    import os
    from dataclasses import fields
    env = os.environ if environ is None else environ
    kw = {}
    defaults = Settings()
    for f in fields(Settings):
        key = f"AUTHZ_RAG_{f.name.upper()}"
        if key + "_FILE" in env:
            with open(env[key + "_FILE"], "rb") as fh:
                raw = fh.read().strip()
        elif key in env:
            raw = env[key].encode()
        else:
            continue
        cur = getattr(defaults, f.name)
        if isinstance(cur, bytes):
            kw[f.name] = raw
        elif isinstance(cur, bool):
            kw[f.name] = raw.decode().lower() in ("1", "true", "yes", "on")
        elif isinstance(cur, int):
            kw[f.name] = int(raw)
        elif isinstance(cur, float):
            kw[f.name] = float(raw)
        else:
            kw[f.name] = raw.decode()
    return Settings(**kw)
