from __future__ import annotations

import hashlib
import secrets
import socket
import uuid
import ipaddress
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.dependencies import current_database, require_auth

router = APIRouter(prefix="/api/pairing", tags=["pairing"])

def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()

def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def laptop_host(request: Request) -> str:
    requested = request.headers.get("host", "").rsplit(":", 1)[0].strip("[]")
    if requested and requested not in {"localhost", "127.0.0.1", "::1"}:
        return requested
    try:
        candidates = socket.getaddrinfo(socket.gethostname(), None, type=socket.SOCK_STREAM)
        for candidate in candidates:
            address = candidate[4][0].split("%", 1)[0]
            parsed = ipaddress.ip_address(address)
            if parsed.is_private and not parsed.is_loopback and parsed.version == 4:
                return address
    except OSError:
        pass
    return requested or "localhost"

def require_admin(request: Request) -> None:
    if getattr(request.state, "auth_kind", "") != "admin":
        raise HTTPException(403, "Pairing management requires the laptop's local access token")

class PairRequest(BaseModel):
    challenge_id: str = Field(min_length=36, max_length=36)
    challenge: str = Field(min_length=32, max_length=128)
    request_id: str = Field(min_length=36, max_length=36)
    device_name: str = Field(min_length=1, max_length=80)
    device_type: str = Field(pattern="^(laptop|phone)$")
    platform: str = Field(min_length=1, max_length=80)

class DecideRequest(BaseModel):
    challenge_id: str = Field(min_length=36, max_length=36)

@router.post("/create", dependencies=[Depends(require_auth)])
def create_pairing(request: Request, database=Depends(current_database)):
    require_admin(request)
    challenge_id, challenge = str(uuid.uuid4()), secrets.token_urlsafe(32)
    created = datetime.now(timezone.utc)
    expiry = created + timedelta(seconds=request.app.state.settings.pairing_ttl_seconds)
    database.create_pairing({"id": challenge_id, "challenge_hash": digest(challenge), "created_at": created.isoformat(), "expires_at": expiry.isoformat()})
    settings = request.app.state.settings
    scheme = "https" if settings.https_enabled or request.url.scheme == "https" else "http"
    host = f"{settings.public_hostname}:{settings.server_port}" if settings.desktop_mode else f"{laptop_host(request)}:5173"
    laptop_name = socket.gethostname()
    url = f"{scheme}://{host}/?pair={challenge_id}&challenge={challenge}&laptop={laptop_name}"
    return {"challenge_id": challenge_id, "challenge": challenge, "pairing_url": url, "expires_at": expiry.isoformat(), "laptop_name": laptop_name, "transport": scheme}

@router.post("/request")
def request_pairing(payload: PairRequest, request: Request, database=Depends(current_database)):
    remote = request.client.host if request.client else "unknown"
    request.app.state.auth_limiter.check(remote)
    now = stamp()
    pair = database.get_pairing(payload.challenge_id)
    if not pair or not secrets.compare_digest(pair["challenge_hash"], digest(payload.challenge)):
        request.app.state.auth_limiter.failed(remote)
        raise HTTPException(404, "Pairing challenge is invalid or expired")
    if not database.submit_pairing(payload.challenge_id, digest(payload.challenge), payload.request_id, payload.device_name.strip(), payload.device_type, payload.platform, now):
        raise HTTPException(409, "Pairing challenge has already been used or expired")
    request.app.state.auth_limiter.succeeded(remote)
    notifier = getattr(request.app.state, "notifier", None)
    if notifier:
        notifier.send("pair-request", "New device pairing request", f"{payload.device_name} is requesting access.", payload.request_id)
    return {"status": "requested", "request_id": payload.request_id}

@router.get("/status/{challenge_id}")
def pairing_status(challenge_id: str, challenge: str, request: Request, database=Depends(current_database)):
    pair = database.get_pairing(challenge_id)
    if not pair or not secrets.compare_digest(pair["challenge_hash"], digest(challenge)):
        raise HTTPException(404, "Pairing challenge is invalid or expired")
    if datetime.fromisoformat(pair["expires_at"]) <= datetime.now(timezone.utc) and pair["status"] not in {"approved", "rejected"}:
        database.set_pairing_status(challenge_id, "expired")
        return {"status": "expired"}
    result = {"status": pair["status"], "device_name": pair["device_name"]}
    # Credential is returned only to the holder of the one-time QR challenge.
    if pair["status"] == "approved":
        credential = request.app.state.pairing_credentials.pop(challenge_id, None)
        result.update({"device_id": pair["device_id"], "credential": credential})
    return result

@router.post("/approve", dependencies=[Depends(require_auth)])
def approve_pairing(payload: DecideRequest, request: Request, database=Depends(current_database)):
    require_admin(request)
    pair = database.get_pairing(payload.challenge_id)
    if not pair or pair["status"] != "requested" or datetime.fromisoformat(pair["expires_at"]) <= datetime.now(timezone.utc):
        raise HTTPException(409, "Pairing request is no longer pending")
    device_id, credential = str(uuid.uuid4()), secrets.token_urlsafe(32)
    now = stamp()
    ip = request.client.host if request.client else ""
    if not database.approve_pairing_atomic(payload.challenge_id, device_id, digest(credential), now, ip):
        raise HTTPException(409, "Pairing request is no longer pending")
    # Plaintext exists only in process memory until the one-time challenge holder polls.
    request.app.state.pairing_credentials[payload.challenge_id] = credential
    notifier = getattr(request.app.state, "notifier", None)
    if notifier:
        notifier.send("paired", "Device paired", f"{pair['device_name']} is now paired.", device_id)
    return {"status": "approved", "device_id": device_id}

@router.post("/reject", dependencies=[Depends(require_auth)])
def reject_pairing(payload: DecideRequest, request: Request, database=Depends(current_database)):
    require_admin(request)
    if not database.decide_pairing(payload.challenge_id, False, stamp()):
        raise HTTPException(409, "Pairing request is no longer pending")
    return {"status": "rejected"}

@router.get("/pending", dependencies=[Depends(require_auth)])
def pending_pairings(request: Request, database=Depends(current_database)):
    require_admin(request)
    return {"requests": database.list_pending_pairings(stamp())}
