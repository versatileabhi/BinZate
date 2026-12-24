from __future__ import annotations

import asyncio
import hmac
import ipaddress
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.devices import router as devices_router
from app.api.pairing import router as pairing_router
from app.api.auth import router as auth_router
from app.api.transfers import router as transfers_router
from app.core.config import Settings
from app.core.security import AuthRateLimiter, require_private_lan
from app.database.database import Database
from app.services.storage_service import StorageService
from app.services.transfer_service import TransferService
from app.services.websocket_manager import WebSocketManager
from app.services.discovery_service import DiscoveryService
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger("binzate")


def create_app(settings: Settings | None = None, desktop_manager=None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.database_path)
    storage = StorageService(settings.storage_dir, settings.max_upload_bytes, settings.temp_ttl_seconds)
    stale_before = (datetime.now(timezone.utc) - timedelta(seconds=settings.temp_ttl_seconds)).isoformat()
    database.fail_stale_transfers(stale_before)
    sockets = WebSocketManager()
    service = TransferService(database, storage, sockets)

    discovery = DiscoveryService(settings.server_port)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not settings.allow_test_clients:
            discovery.start()
        try:
            yield
        finally:
            if not settings.allow_test_clients:
                discovery.stop()

    app = FastAPI(title="BinZate Local Transfer API", version="0.4.0", description="Local file transfer API. Desktop mode uses local HTTPS; development mode is unencrypted HTTP.", lifespan=lifespan)
    app.state.settings = settings
    app.state.desktop_manager = desktop_manager or settings.desktop_manager
    app.state.database = database
    app.state.storage = storage
    app.state.websocket_manager = sockets
    app.state.transfer_service = service
    app.state.access_token = settings.get_or_create_token()
    app.state.auth_limiter = AuthRateLimiter()
    app.state.pairing_credentials = {}
    app.state.notifier = None
    app.state.discovery = discovery

    private_origin_regex = r"^http://(?:localhost|127\.0\.0\.1|10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}):5173$"
    app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_origin_regex=private_origin_regex, allow_credentials=False, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Authorization", "Content-Type"], expose_headers=["X-Content-SHA256", "Content-Disposition"])

    @app.middleware("http")
    async def lan_only(request, call_next):
        try:
            require_private_lan(request)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        return await call_next(request)

    @app.get("/api/health", tags=["health"])
    def health():
        current = app.state.settings
        return {"status": "ok", "service": "binzate", "maxUploadBytes": current.max_upload_bytes, "auth": "temporary-token-and-paired-device-credentials", "transport": "local-https" if current.https_enabled else "unencrypted-development-http", "secure": current.https_enabled}

    app.include_router(devices_router)
    app.include_router(pairing_router)
    app.include_router(auth_router)
    app.include_router(transfers_router)
    if settings.desktop_mode:
        from app.desktop.api import router as desktop_router
        app.include_router(desktop_router)

    @app.websocket("/ws/transfers")
    async def transfer_events(websocket: WebSocket):
        host = websocket.client.host if websocket.client else "127.0.0.1"
        device_id = ""
        try:
            test_client_allowed = host == "testclient" and settings.allow_test_clients
            address = ipaddress.ip_address("127.0.0.1" if test_client_allowed else host.split("%", 1)[0])
            if not (address.is_loopback or address.is_private or address.is_link_local):
                await websocket.close(code=4403, reason="Local network only")
                return
            await websocket.accept()
            hello = await asyncio.wait_for(websocket.receive_json(), timeout=10)
            supplied = hello.get("token", "") if isinstance(hello, dict) else ""
            candidate_id = hello.get("deviceId", "") if isinstance(hello, dict) else ""
            if not isinstance(candidate_id, str) or not 8 <= len(candidate_id) <= 80:
                await websocket.close(code=4400, reason="Register this device first")
                return
            device_id = candidate_id
            limiter: AuthRateLimiter = app.state.auth_limiter
            limiter.check(host)
            paired = database.get_device_by_credential_hash(__import__("hashlib").sha256(supplied.encode()).hexdigest()) if isinstance(supplied, str) else None
            admin = isinstance(supplied, str) and hmac.compare_digest(supplied, app.state.access_token)
            if not paired and not admin:
                limiter.failed(host); await websocket.close(code=4401, reason="Authentication required"); return
            limiter.succeeded(host)
            device = paired if paired and paired["id"] == device_id else database.get_device(device_id)
            if not device:
                await websocket.close(code=4404, reason="Register this device first")
                return
            if device.get("revoked_at") or (paired and paired["id"] != device_id):
                await websocket.close(code=4401, reason="Device credential revoked or identity mismatch")
                return
            first = await sockets.connect(device_id, websocket)
            database.update_device_seen(device_id, datetime.now(timezone.utc).isoformat())
            await websocket.send_json({"type": "auth.ok", "data": {"deviceId": device_id}})
            if first:
                await sockets.broadcast({"type": "device.updated", "data": {"id": device_id, "name": device["name"], "type": device["device_type"], "connected": True}})
            for record in database.list_transfers(limit=1000):
                if record["status"] in {"receiving", "ready", "active", "paused"}:
                    await websocket.send_json({"type": "transfer.updated", "data": service.public_record(record, device_id)})
            while True:
                # Client pings keep the session and last-active timestamp current.
                message: Any = await websocket.receive_json()
                if isinstance(message, dict) and message.get("type") == "ping":
                    database.update_device_seen(device_id, datetime.now(timezone.utc).isoformat())
                    await websocket.send_json({"type": "pong"})
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        except HTTPException as exc:
            code = 4429 if exc.status_code == 429 else 4401
            try: await websocket.close(code=code, reason=exc.detail)
            except Exception: pass
        except Exception:
            logger.exception("WebSocket session failed")
            try: await websocket.close(code=1011, reason="Transfer socket closed")
            except Exception: pass
        finally:
            if device_id:
                last = await sockets.disconnect(device_id, websocket)
                if last:
                    device = database.get_device(device_id)
                    await sockets.broadcast({"type": "device.updated", "data": {"id": device_id, "name": device["name"] if device else "Device", "connected": False}})
                    notifier = getattr(app.state, "notifier", None)
                    if notifier:
                        notifier.send("disconnected", "Device disconnected", f"{device['name'] if device else 'A device'} went offline.", device_id)

    if settings.desktop_mode and settings.frontend_dir and (settings.frontend_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(settings.frontend_dir), html=True), name="frontend")

    return app


app = create_app()
