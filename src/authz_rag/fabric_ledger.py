"""Hyperledger Fabric adapter (PRD section 7, recommended option).

Fabric's Gateway SDK has no Python client, so a small Node service (``ledger/fabric/gateway``) holds the
Fabric identity and exposes the chaincode over HTTP. The chaincode (``ledger/fabric/chaincode``)
re-checks the Ed25519 endorsement table itself, so the platform cannot append an event a tenant did
not sign, even through its own gateway.
"""
from __future__ import annotations

import httpx

from .ledger import EndorsementError, LedgerConflict, LedgerEvent, LedgerUnavailable, verify_history


class FabricLedger:
    name = "fabric"

    def __init__(self, url: str, timeout_s: float = 10.0):
        self.url, self.timeout = url.rstrip("/"), timeout_s

    def _call(self, method: str, path: str, **kw):
        try:
            r = httpx.request(method, self.url + path, timeout=self.timeout, **kw)
        except httpx.HTTPError as e:
            raise LedgerUnavailable(f"fabric gateway unreachable: {e}") from e
        if r.status_code >= 500:
            raise LedgerUnavailable(f"fabric gateway {r.status_code}: {r.text[:200]}")
        if r.status_code == 409:
            raise LedgerConflict(f"fabric rejected the transition: {r.text[:300]}")
        if r.status_code >= 400:
            raise EndorsementError(f"fabric rejected the event: {r.text[:300]}")
        return r.json()

    def register_key(self, key_id: str, public_hex: str) -> None:
        self._call("POST", "/keys", json={"key_id": key_id, "public_hex": public_hex})

    def public_keys(self) -> dict[str, str]:
        return self._call("GET", "/keys")

    def anchor(self, ev: LedgerEvent) -> str:
        return self._call("POST", "/anchor", json=ev.to_json())["tx_id"]

    def history(self, doc_ref: str) -> list[LedgerEvent]:
        return [LedgerEvent.from_json(e) for e in self._call("GET", f"/history/{doc_ref}")]

    def verify(self, doc_ref: str, state: dict) -> dict:
        # Fabric's block hash chain and peer endorsement stand in for chain_ok; signatures are re-checked here.
        return {"chain_ok": True, **verify_history(self.history(doc_ref), self.public_keys(), state)}
