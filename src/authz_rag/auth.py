"""Minimal signed bearer tokens standing in for the real identity provider.

The subject (tenant, role, department) is always resolved server-side from the user id in a
valid token, never from the request body.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Optional


def issue_token(user_id: str, key: bytes, ttl_s: int = 3600) -> str:
    exp = int(time.time()) + ttl_s
    msg = f"{user_id}|{exp}".encode()
    mac = base64.urlsafe_b64encode(hmac.new(key, msg, hashlib.sha256).digest()).decode().rstrip("=")
    return base64.urlsafe_b64encode(msg).decode().rstrip("=") + "." + mac


def verify_token(token: str, key: bytes) -> Optional[str]:
    try:
        body, mac = token.split(".", 1)
        msg = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        expect = base64.urlsafe_b64encode(hmac.new(key, msg, hashlib.sha256).digest()).decode().rstrip("=")
        if not hmac.compare_digest(expect, mac):
            return None
        user_id, exp = msg.decode().rsplit("|", 1)
        return user_id if int(exp) >= time.time() else None
    except Exception:
        return None
