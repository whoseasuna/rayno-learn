"""Authentication primitives: password hashing, JWT sessions, Telegram initData.

Only the standard library is used for hashing so the project installs cleanly
on any platform (no native bcrypt wheel required).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import parse_qsl

import jwt

from .config import settings

PBKDF2_ITERATIONS = 210_000


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        expected = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), int(iterations))
        return hmac.compare_digest(expected.hex(), digest)
    except (ValueError, TypeError):
        return False


def create_token(subject: str, kind: str = "user", extra: Optional[Dict[str, Any]] = None) -> str:
    now = datetime.now(timezone.utc)
    payload: Dict[str, Any] = {
        "sub": subject,
        "kind": kind,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.jwt_ttl_hours)).timestamp()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def validate_telegram_init_data(init_data: str, bot_token: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Validate Telegram Mini App initData using the documented HMAC scheme."""
    token = bot_token or settings.telegram_bot_token
    if not token or not init_data:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    except ValueError:
        return None
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        return None

    data_check_string = "\n".join(f"{key}={pairs[key]}" for key in sorted(pairs))
    secret_key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    computed = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(computed, received_hash):
        return None

    auth_date = pairs.get("auth_date")
    try:
        if auth_date and time.time() - int(auth_date) > 86_400:
            return None
    except ValueError:
        return None

    user_payload: Dict[str, Any] = {}
    if pairs.get("user"):
        try:
            user_payload = json.loads(pairs["user"])
        except json.JSONDecodeError:
            return None
    return {"user": user_payload, "auth_date": pairs.get("auth_date"), "raw": pairs}


class RateLimiter:
    """Small in-process sliding-window limiter.

    Suitable for a single-instance deployment. For multi-instance production
    deployments move this to Redis (documented in README).
    """

    def __init__(self, max_events: int, window_seconds: int):
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._events: Dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        events = [stamp for stamp in self._events.get(key, []) if now - stamp < self.window_seconds]
        if len(events) >= self.max_events:
            self._events[key] = events
            return False
        events.append(now)
        self._events[key] = events
        return True


def b64decode_padding(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
