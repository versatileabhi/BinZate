from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.dependencies import require_auth
from app.desktop.certificates import local_addresses
from app.desktop.startup import is_startup_enabled, set_startup

router = APIRouter(prefix="/api/desktop", tags=["desktop"], dependencies=[Depends(require_auth)])


def manager(request: Request):
    if getattr(request.state, "auth_kind", "") != "admin":
        raise HTTPException(403, "Desktop settings require the local laptop token")
    value = request.app.state.desktop_manager
    if value is None:
        raise HTTPException(503, "Desktop runtime is unavailable")
    return value


class SettingsUpdate(BaseModel):
    start_with_windows: bool | None = None
    launch_minimized: bool | None = None
    minimize_to_tray: bool | None = None
    notifications_enabled: bool | None = None
    download_dir: str | None = Field(default=None, max_length=500)
    max_upload_bytes: int | None = Field(default=None, ge=1_048_576, le=1_099_511_627_776)
    theme: Literal["dark", "light", "system"] | None = None



def summary(runtime) -> dict:
    preferences = runtime.preferences.snapshot()
    target = Path(preferences["download_dir"])
    target.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(target)
    with runtime.database.connect() as db:
        total = db.execute("SELECT COALESCE(SUM(file_size),0) AS total FROM transfers WHERE status='completed'").fetchone()["total"]
    addresses = [str(value) for value in local_addresses() if not value.is_loopback]
    return {
        **preferences,
        "start_with_windows": is_startup_enabled(),
        "https_enabled": runtime.settings.https_enabled,
        "hostname": runtime.settings.public_hostname,
        "local_ips": addresses,
        "discovery_active": bool(runtime.discovery and runtime.discovery.info),
        "certificate_expires_at": runtime.certificates.expires_at.isoformat(),
        "certificate_path": str(runtime.certificates.ca_certificate),
        "storage_available_bytes": usage.free,
        "transferred_bytes": int(total or 0),
    }


@router.get("/settings")
def get_settings(request: Request):
    return summary(manager(request))


@router.patch("/settings")
def update_settings(payload: SettingsUpdate, request: Request):
    runtime = manager(request)
    changes = payload.model_dump(exclude_none=True)
    if "start_with_windows" in changes:
        requested = bool(changes["start_with_windows"])
        actual = set_startup(requested, runtime.executable, runtime.entrypoint, bool(changes.get("launch_minimized", runtime.preferences.value.launch_minimized)))
        if requested and not actual:
            raise HTTPException(500, "Windows startup registration failed")
    new_dir = Path(changes.get("download_dir", runtime.preferences.value.download_dir)).expanduser().resolve()
    new_dir.mkdir(parents=True, exist_ok=True)
    current_root = runtime.storage.root.resolve()
    if new_dir != current_root:
        legacy = runtime.preferences.value.legacy_storage_dirs or []
        if str(current_root) not in legacy:
            legacy.append(str(current_root))
        changes["legacy_storage_dirs"] = legacy
        storage = runtime.storage
        storage.root = new_dir
        storage.incoming, storage.outgoing, storage.temporary = new_dir / "Incoming", new_dir / "Outgoing", new_dir / "Temporary"
        for folder in (storage.incoming, storage.outgoing, storage.temporary):
            folder.mkdir(parents=True, exist_ok=True)
        storage.legacy_roots = [Path(item) for item in legacy if Path(item).resolve() != new_dir]
    if "max_upload_bytes" in changes:
        runtime.storage.max_file_bytes = int(changes["max_upload_bytes"])
    runtime.preferences.update(**changes)
    request.app.state.settings = request.app.state.settings.__class__(**{**request.app.state.settings.__dict__, "max_upload_bytes": runtime.storage.max_file_bytes, "storage_dir_override": runtime.storage.root})
    return summary(runtime)


@router.post("/open-download-folder")
def open_download_folder(request: Request):
    runtime = manager(request)
    if os.name != "nt":
        raise HTTPException(501, "Opening a folder is available from the Windows desktop app")
    os.startfile(runtime.storage.root)
    return {"opened": True}


@router.post("/open-certificate-folder")
def open_certificate_folder(request: Request):
    runtime = manager(request)
    if os.name != "nt":
        raise HTTPException(501, "Opening a folder is available from the Windows desktop app")
    os.startfile(runtime.certificates.ca_certificate.parent)
    return {"opened": True}


@router.post("/clean-temporary")
def clean_temporary(request: Request):
    runtime = manager(request)
    return {"removed": runtime.storage.cleanup_expired_temporary()}
