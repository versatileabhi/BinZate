from __future__ import annotations

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.dependencies import current_database, require_auth
from app.schemas.transfer import DeviceRegistration

router = APIRouter(prefix="/api/devices", tags=["devices"], dependencies=[Depends(require_auth)])

class RenameDevice(BaseModel):
    name: str = Field(min_length=1, max_length=80)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("")
def list_devices(request: Request, database=Depends(current_database)):
    manager = request.app.state.websocket_manager
    return {"devices": [{"id": d["id"], "name": d["name"], "type": d["device_type"], "platform": d.get("platform"), "paired_at": d.get("paired_at"), "last_active_at": d["last_active_at"], "last_ip": d.get("last_ip"), "revoked": bool(d.get("revoked_at")), "connected": manager.is_connected(d["id"])} for d in database.list_devices() if not d.get("revoked_at")]}


@router.post("/register")
async def register_device(payload: DeviceRegistration, request: Request, database=Depends(current_database)):
    if getattr(request.state, "auth_kind", "") != "admin":
        raise HTTPException(403, "Paired devices do not need registration")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Device name cannot be empty")
    database.upsert_device(payload.id, name, payload.type, now())
    await request.app.state.websocket_manager.broadcast({"type": "device.updated", "data": {"id": payload.id, "name": name, "type": payload.type, "connected": request.app.state.websocket_manager.is_connected(payload.id), "lastActiveAt": now()}})
    return {"id": payload.id, "name": name, "type": payload.type, "connected": request.app.state.websocket_manager.is_connected(payload.id)}

@router.patch("/{device_id}")
def rename_device(device_id: str, payload: RenameDevice, request: Request, database=Depends(current_database)):
    if getattr(request.state, "auth_kind", "") != "admin" and getattr(request.state, "auth_device_id", "") != device_id:
        raise HTTPException(403, "You can rename only this device")
    name = payload.name.strip()
    if not name or not database.rename_device(device_id, name):
        raise HTTPException(404, "Device not found")
    return {"id": device_id, "name": name}

@router.delete("/{device_id}")
async def revoke_device(device_id: str, request: Request, database=Depends(current_database)):
    if getattr(request.state, "auth_kind", "") != "admin":
        raise HTTPException(403, "Device revocation requires the laptop's local access token")
    if not database.revoke_device(device_id, now()):
        raise HTTPException(404, "Device not found")
    manager = request.app.state.websocket_manager
    await manager.close_device(device_id)
    await manager.broadcast({"type": "device.updated", "data": {"id": device_id, "connected": False, "revoked": True}})
    return {"id": device_id, "revoked": True}
