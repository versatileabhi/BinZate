from __future__ import annotations

from fastapi import Header, HTTPException, Request
from app.core.security import authenticate_request


def require_auth(request: Request, authorization: str | None = Header(default=None)) -> None:
    authenticate_request(request, authorization)


def current_service(request: Request):
    return request.app.state.transfer_service


def current_database(request: Request):
    return request.app.state.database


def require_registered_device(database, device_id: str) -> dict:
    device = database.get_device(device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device is not registered")
    return device
