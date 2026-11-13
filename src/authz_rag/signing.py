"""HMAC signatures over authorization attributes held in the index payload."""
from __future__ import annotations

import base64
import hashlib
import hmac


class Signer:
    def __init__(self, key: bytes):
        self._key = key

    @staticmethod
    def _msg(doc_id: str, tenant_id: str, policy_version: int) -> bytes:
        return f"{doc_id}|{tenant_id}|{policy_version}".encode()

    def sign(self, doc_id: str, tenant_id: str, policy_version: int) -> str:
        mac = hmac.new(self._key, self._msg(doc_id, tenant_id, policy_version), hashlib.sha256)
        return base64.urlsafe_b64encode(mac.digest()).decode()

    def verify(self, doc_id, tenant_id, policy_version, sig) -> bool:
        if not sig or doc_id is None or tenant_id is None or policy_version is None:
            return False
        return hmac.compare_digest(self.sign(doc_id, tenant_id, int(policy_version)), sig)
