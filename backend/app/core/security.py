from __future__ import annotations

import hmac
import ipaddress
import time
from datetime import datetime, timezone
from collections import defaultdict, deque
from fastapi import HTTPException, Request, status


def require_private_lan(request: Request) -> None:
    host = request.client.host if request.client else "127.0.0.1"
    if host == "testclient" and getattr(request.app.state.settings, "allow_test_clients", False):
        return
    try:
        address = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        raise HTTPException(status_code=403, detail="Only local-network clients are allowed")
    if not (address.is_loopback or address.is_private or address.is_link_local):
        raise HTTPException(status_code=403, detail="Only local-network clients are allowed")


class AuthRateLimiter:
    def __init__(self, max_attempts: int = 10, window_seconds: int = 60) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.failures: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now = time.monotonic()
        attempts = self.failures[key]
        while attempts and now - attempts[0] > self.window_seconds:
            attempts.popleft()
        if len(attempts) >= self.max_attempts:
            raise HTTPException(status_code=429, detail="Too many failed authentication attempts; try again shortly")

    def failed(self, key: str) -> None:
        self.failures[key].append(time.monotonic())

    def succeeded(self, key: str) -> None:
        self.failures.pop(key, None)


def authenticate_request(request: Request, authorization: str | None) -> None:
    require_private_lan(request)
    host = request.client.host if request.client else "unknown"
    limiter: AuthRateLimiter = request.app.state.auth_limiter
    limiter.check(host)
    supplied = authorization.removeprefix("Bearer ").strip() if authorization else ""
    # Paired credentials are random 256-bit bearer secrets. Only their SHA-256
    # digest is persisted; legacy laptop token remains for pairing/admin setup.
    if supplied:
        import hashlib
        device = request.app.state.database.get_device_by_credential_hash(hashlib.sha256(supplied.encode()).hexdigest())
        if device:
            limiter.succeeded(host)
            request.state.auth_device_id = device["id"]
            request.state.auth_kind = "paired"
            request.app.state.database.update_device_seen(device["id"], datetime.now(timezone.utc).isoformat(), host)
            return
    expected: str = request.app.state.access_token
    if not supplied or not hmac.compare_digest(supplied, expected):
        limiter.failed(host)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="A valid BinZate LAN access token is required")
    limiter.succeeded(host)
    request.state.auth_kind = "admin"
