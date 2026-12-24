from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from app.api.dependencies import current_database, require_auth

router = APIRouter(prefix="/api/auth", tags=["authentication"], dependencies=[Depends(require_auth)])

@router.post("/refresh")
async def refresh_credential(request: Request, database=Depends(current_database)):
    device_id = getattr(request.state, "auth_device_id", None)
    if not device_id:
        raise HTTPException(400, "Only a paired device can rotate its credential")
    credential = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc).isoformat()
    database.rotate_device_credential(device_id, hashlib.sha256(credential.encode()).hexdigest(), now, request.client.host if request.client else "")
    await request.app.state.websocket_manager.close_device(device_id)
    return {"device_id": device_id, "credential": credential}

@router.post("/revoke")
async def revoke_own_credential(request: Request, database=Depends(current_database)):
    device_id = getattr(request.state, "auth_device_id", None)
    if not device_id:
        raise HTTPException(400, "Only a paired device can revoke its own credential")
    database.revoke_device(device_id, datetime.now(timezone.utc).isoformat())
    await request.app.state.websocket_manager.close_device(device_id)
    return {"revoked": True}
