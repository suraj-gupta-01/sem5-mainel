"""Ed25519 signatures over the authorization attributes held in the index payload (PRD L6.2).

The signed message binds chunk_id, doc_id, tenant and policy_version, so a valid signature cannot be
moved to another chunk. Only ingestion/recovery hold the ``Signer`` (private key); the gateway and
reconciler get a ``Verifier`` (public key only).
"""
from __future__ import annotations

import base64
import hashlib

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def _msg(chunk_id: str, doc_id: str, tenant_id: str, policy_version: int) -> bytes:
    return f"{chunk_id}|{doc_id}|{tenant_id}|{policy_version}".encode()


class Verifier:
    def __init__(self, public_key: Ed25519PublicKey):
        self._pub = public_key

    def verify(self, chunk_id, doc_id, tenant_id, policy_version, sig) -> bool:
        if not sig or None in (chunk_id, doc_id, tenant_id, policy_version):
            return False
        try:
            self._pub.verify(base64.urlsafe_b64decode(sig), _msg(chunk_id, doc_id, tenant_id, int(policy_version)))
            return True
        except (InvalidSignature, ValueError, TypeError):
            return False


class Signer:
    def __init__(self, seed: bytes):
        # Any-length secret -> 32-byte Ed25519 seed. Real deployments pass a 32-byte seed from a secrets manager.
        self._key = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(seed).digest())

    def sign(self, chunk_id: str, doc_id: str, tenant_id: str, policy_version: int) -> str:
        return base64.urlsafe_b64encode(self._key.sign(_msg(chunk_id, doc_id, tenant_id, policy_version))).decode()

    def verifier(self) -> Verifier:
        return Verifier(self._key.public_key())
