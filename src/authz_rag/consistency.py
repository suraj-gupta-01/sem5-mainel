"""Revocation & Policy-Consistency Handler (C5).

* ``strong``  : epoch read from the registry on every request -> revocation effective
                for the next request after commit (delay ~ 0).
* ``bounded`` : epoch refreshed at most every T ms -> cached decisions may survive a
                revocation for at most T. Cache *misses* always hit the registry, so
                only cached ALLOWs can be stale, and only within T.
Decision-cache entries are tagged with the epoch they were computed under and with a
fingerprint of the (untrusted) hint, so payload tampering never reuses a cached ALLOW.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Optional

from .models import Decision, Hint
from .registry import PolicyRegistry


class EpochTracker:
    def __init__(self, registry: PolicyRegistry, mode: str, staleness_ms: int):
        self.registry = registry
        self.mode = mode
        self.staleness_s = staleness_ms / 1000
        self._epoch: Optional[int] = None
        self._read_at = 0.0
        self._lock = threading.Lock()

    def current(self) -> int:
        """May raise RegistryError: callers must fail closed."""
        if self.mode == "strong" or self.staleness_s == 0:   # T = 0 is strong (defect 3)
            return self.registry.get_epoch()
        with self._lock:
            now = time.perf_counter()
            if self._epoch is None or now - self._read_at > self.staleness_s:
                self._epoch = self.registry.get_epoch()
                self._read_at = now
            return self._epoch


def hint_fingerprint(h: Hint) -> tuple:
    return (h.doc_id, h.tenant_id, h.policy_version, h.sig)


class DecisionCache:
    def __init__(self, max_entries: int = 100_000):
        self._d: OrderedDict = OrderedDict()
        self._max = max_entries
        self._lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, user_id: str, hint: Hint, epoch: int) -> Optional[Decision]:
        key = (user_id, hint.chunk_id, hint_fingerprint(hint))
        with self._lock:
            v = self._d.get(key)
            if v is not None and v[0] == epoch:
                self._d.move_to_end(key)
                self.hits += 1
                return v[1]
            self.misses += 1
            return None

    def put(self, user_id: str, hint: Hint, epoch: int, d: Decision) -> None:
        key = (user_id, hint.chunk_id, hint_fingerprint(hint))
        with self._lock:
            self._d[key] = (epoch, d)
            self._d.move_to_end(key)
            while len(self._d) > self._max:
                self._d.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()
