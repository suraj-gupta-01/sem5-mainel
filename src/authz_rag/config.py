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
    chunk_words: int = 120
    chunk_overlap: int = 20

    # retrieval
    k: int = 5
    overfetch: int = 3                   # k' = k * overfetch candidates before authorization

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
