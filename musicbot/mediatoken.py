"""Signed tokens for /media/ URLs: <img> tags and Telegram's thumbnail fetcher can't send headers."""

import hashlib
import hmac
import time

TOKEN_TTL = 12 * 3600


def _secret(bot_token: str) -> bytes:
    return hashlib.sha256(f"media:{bot_token}".encode()).digest()


def make(bot_token: str, user_id: int, ttl: int = TOKEN_TTL) -> str:
    payload = f"{user_id}.{int(time.time()) + ttl}"
    return f"{payload}.{hmac.new(_secret(bot_token), payload.encode(), 'sha256').hexdigest()[:32]}"


def check(bot_token: str, token: str) -> int | None:
    payload, _, signature = token.rpartition(".")
    expected = hmac.new(_secret(bot_token), payload.encode(), "sha256").hexdigest()[:32]
    try:
        user_id, expires = (int(x) for x in payload.split("."))
    except ValueError:
        return None
    return user_id if hmac.compare_digest(signature, expected) and expires > time.time() else None
