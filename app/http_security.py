"""
Shared HTTP security helpers for CortexCICD.

Provides:
- Trusted-proxy-aware client IP extraction (`get_client_ip`)
- Per-session CSRF token management & validation (`get_csrf_token`, `validate_csrf`)
- Thread-safe sliding-window login brute-force rate limiting
"""

from __future__ import annotations

import hmac
import os
import secrets
import threading
import time
from collections import defaultdict
from flask import current_app, request, session

_login_lock = threading.Lock()
_failed_logins: dict[str, list[float]] = defaultdict(list)
_LOGIN_WINDOW_SECS = 300   # 5 minutes
_MAX_FAILURES_PER_PAIR = 5
_MAX_FAILURES_PER_IP = 15
_redis_client = None


def _get_security_redis():
    """Return a shared Redis client for distributed rate limiting if configured."""
    global _redis_client
    url = (os.getenv("REDIS_URL") or "").strip()
    if not url:
        return None
    if _redis_client is not None:
        return _redis_client
    try:
        import redis
        client = redis.Redis.from_url(url, socket_connect_timeout=1)
        client.ping()
        _redis_client = client
        return client
    except Exception:
        return None


def get_client_ip() -> str:
    """
    Resolve client IP safely. Only trusts X-Forwarded-For up to
    TRUSTED_PROXY_COUNT hops; otherwise returns socket remote_addr.
    """
    try:
        trusted = int(current_app.config.get("TRUSTED_PROXY_COUNT", os.getenv("TRUSTED_PROXY_COUNT", "0")))
    except (TypeError, ValueError):
        trusted = 0

    remote = request.remote_addr or "127.0.0.1"
    if trusted > 0:
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            parts = [p.strip() for p in xff.split(",") if p.strip()]
            if parts:
                idx = max(0, len(parts) - trusted)
                return parts[idx]
    return remote


def get_csrf_token() -> str:
    """Return current session CSRF token, generating one on first access."""
    tok = session.get("csrf_token")
    if not tok:
        tok = secrets.token_urlsafe(32)
        session["csrf_token"] = tok
    return tok


def should_enforce_csrf() -> bool:
    """
    Enforce CSRF in production/non-test requests, or when ENFORCE_CSRF=True
    is explicitly requested (e.g. automated CSRF security tests).
    """
    if current_app.config.get("ENFORCE_CSRF"):
        return True
    if current_app.config.get("TESTING"):
        return False
    return os.getenv("DISABLE_CSRF", "false").lower() not in ("true", "1")


def validate_csrf_token(presented: str | None = None) -> bool:
    """Validate presented CSRF header/form token against session token."""
    expected = session.get("csrf_token")
    if not expected:
        return False
    token = (
        presented
        or request.headers.get("X-CSRF-Token")
        or request.form.get("csrf_token")
        or ""
    ).strip()
    return bool(token) and hmac.compare_digest(token, expected)


_MAX_TRACKED_KEYS = 5000


def _prune(timestamps: list[float], now: float) -> list[float]:
    cutoff = now - _LOGIN_WINDOW_SECS
    return [ts for ts in timestamps if ts > cutoff]


def _evict_expired_keys(now: float) -> None:
    """Drop stale keys to keep in-memory rate limiter bounded."""
    if len(_failed_logins) < _MAX_TRACKED_KEYS:
        return
    cutoff = now - _LOGIN_WINDOW_SECS
    stale = [k for k, vals in _failed_logins.items() if not vals or vals[-1] <= cutoff]
    for k in stale:
        _failed_logins.pop(k, None)
    if len(_failed_logins) >= _MAX_TRACKED_KEYS:
        # Still full — drop oldest half by last timestamp
        ordered = sorted(_failed_logins.items(), key=lambda kv: kv[1][-1] if kv[1] else 0.0)
        for k, _ in ordered[: len(ordered) // 2]:
            _failed_logins.pop(k, None)


def is_login_rate_limited(client_ip: str, username: str) -> bool:
    """Return True if client IP or (IP, username) exceeded failed attempts."""
    # Check distributed Redis counter first if available
    r = _get_security_redis()
    if r:
        try:
            ip_val = r.get(f"cortex:rate:ip:{client_ip}")
            pair_val = r.get(f"cortex:rate:pair:{client_ip}:{username.lower()}")
            if (ip_val and int(ip_val) >= _MAX_FAILURES_PER_IP) or (pair_val and int(pair_val) >= _MAX_FAILURES_PER_PAIR):
                return True
        except Exception:
            pass

    now = time.monotonic()
    ip_key = f"ip:{client_ip}"
    pair_key = f"pair:{client_ip}:{username.lower()}"
    with _login_lock:
        _failed_logins[ip_key] = _prune(_failed_logins[ip_key], now)
        _failed_logins[pair_key] = _prune(_failed_logins[pair_key], now)
        return (
            len(_failed_logins[pair_key]) >= _MAX_FAILURES_PER_PAIR
            or len(_failed_logins[ip_key]) >= _MAX_FAILURES_PER_IP
        )


def record_login_failure(client_ip: str, username: str) -> None:
    """Record a failed login timestamp for brute-force throttling."""
    r = _get_security_redis()
    if r:
        try:
            ip_k = f"cortex:rate:ip:{client_ip}"
            pair_k = f"cortex:rate:pair:{client_ip}:{username.lower()}"
            pipe = r.pipeline()
            pipe.incr(ip_k)
            pipe.expire(ip_k, _LOGIN_WINDOW_SECS)
            pipe.incr(pair_k)
            pipe.expire(pair_k, _LOGIN_WINDOW_SECS)
            pipe.execute()
        except Exception:
            pass

    now = time.monotonic()
    with _login_lock:
        _evict_expired_keys(now)
        _failed_logins[f"ip:{client_ip}"].append(now)
        _failed_logins[f"pair:{client_ip}:{username.lower()}"].append(now)


def clear_login_failures(client_ip: str, username: str) -> None:
    """Reset failure counter after a successful login."""
    r = _get_security_redis()
    if r:
        try:
            r.delete(f"cortex:rate:pair:{client_ip}:{username.lower()}")
        except Exception:
            pass

    with _login_lock:
        _failed_logins.pop(f"pair:{client_ip}:{username.lower()}", None)

