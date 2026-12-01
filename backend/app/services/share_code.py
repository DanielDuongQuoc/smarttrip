"""Sinh share_code & owner_token (PROJECT_SPEC Mục 12)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import string

SHARE_CODE_PREFIX = "dl-"
SHARE_CODE_ALPHABET = string.ascii_lowercase + string.digits
SHARE_CODE_RANDOM_LEN = 5  # "dl-" + 5 = 8 ký tự, VD dl-9x2k1 (≈ 60,4 triệu mã)

_BLOCKLIST = ("fuck", "shit", "dit", "lon", "cac", "dm", "vcl", "sex")


def generate_share_code() -> str:
    while True:
        body = "".join(secrets.choice(SHARE_CODE_ALPHABET) for _ in range(SHARE_CODE_RANDOM_LEN))
        if not any(bad in body for bad in _BLOCKLIST):
            return SHARE_CODE_PREFIX + body


def generate_owner_token() -> str:
    return "ot_" + secrets.token_hex(16)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_token(token: str | None, token_hash: str | None) -> bool:
    if not token or not token_hash:
        return False
    return hmac.compare_digest(hash_token(token), token_hash.strip())


def new_slot_id() -> str:
    return "s-" + secrets.token_hex(4)
