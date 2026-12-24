from __future__ import annotations

import asyncio
import hashlib
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator
from uuid import uuid4

from fastapi import UploadFile

from app.database.database import Database
from app.services.storage_service import StorageService
from app.services.websocket_manager import WebSocketManager
from app.utils.file_utils import safe_filename


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TransferService:
    def __init__(self, database: Database, storage: StorageService, sockets: WebSocketManager) -> None:
        self.database = database
        self.storage = storage
        self.sockets = sockets
        self.cancel_flags: dict[str, asyncio.Event] = {}
        self.notification_states: dict[str, str] = {}

    def public_record(self, record: dict[str, Any], viewer_id: str | None = None) -> dict[str, Any]:
        source = self.database.get_device(record["source_device_id"]) or {"id": record["source_device_id"], "name": "Unknown device", "device_type": "laptop"}
        destination = self.database.get_device(record["destination_device_id"]) or {"id": record["destination_device_id"], "name": "Unknown device", "device_type": "phone"}
        uploaded = int(record["file_size"] * record["upload_progress"] / 100)
        downloaded = int(record["file_size"] * record["download_progress"] / 100)
        outgoing_view = viewer_id is None or viewer_id == record["source_device_id"]
        transferred = uploaded if outgoing_view else downloaded
        speed = float(record["transfer_speed"] or 0)
        percent = record["upload_progress"] if outgoing_view else record["download_progress"]
        status = {"receiving": "active"}.get(record["status"], record["status"])
        ext = Path(record["filename"]).suffix
        lower_ext = ext.lower()
        if lower_ext == ".pdf": kind = "pdf"
        elif lower_ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic"}: kind = "image"
        elif lower_ext in {".mp4", ".mov", ".mkv", ".webm", ".avi"}: kind = "video"
        elif lower_ext in {".zip", ".7z", ".rar", ".tar", ".gz"}: kind = "zip"
        elif lower_ext in {".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".rtf", ".odt"}: kind = "document"
        else: kind = "unknown"
        return {
            "id": record["id"], "batchId": record["batch_id"], "filename": record["filename"],
            "originalFilename": record["original_filename"], "fileSize": record["file_size"], "sha256": record["sha256"],
            "sourceDeviceId": source["id"], "destinationDeviceId": destination["id"],
            "source": {"id": source["id"], "name": source["name"], "kind": source["device_type"], "online": self.sockets.is_connected(source["id"])},
            "destination": {"id": destination["id"], "name": destination["name"], "kind": destination["device_type"], "online": self.sockets.is_connected(destination["id"])},
            "file": {"name": record["filename"], "extension": ext.lstrip("."), "kind": kind, "sizeBytes": record["file_size"]},
            "direction": "upload" if outgoing_view else "download", "progress": percent,
            "transferredBytes": transferred, "speedBytesPerSecond": speed if status == "active" else None,
            "remainingSeconds": max(0, (record["file_size"] - transferred) / speed) if speed > 0 and status == "active" else None,
            "status": status, "uploadProgress": record["upload_progress"], "downloadProgress": record["download_progress"],
            "transferSpeed": speed, "createdAt": record["created_at"], "completedAt": record["completed_at"], "error": record["error"],
        }

    async def emit(self, record: dict[str, Any]) -> None:
        notifier = getattr(self, "notifier", None)
        status = record.get("status")
        if notifier and status in {"ready", "completed", "failed"} and self.notification_states.get(record["id"]) != status:
            self.notification_states[record["id"]] = status
            size_mb = max(0.1, record.get("file_size", 0) / 1024**2)
            if status == "ready":
                destination = self.database.get_device(record["destination_device_id"])
                if destination and destination.get("device_type") == "laptop":
                    notifier.send("incoming", "Incoming file received", f"{size_mb:.1f} MB is ready to receive.", record["id"])
            elif status == "completed":
                notifier.send("completed", "Transfer completed", f"{size_mb:.1f} MB transferred successfully.", record["id"])
            elif status == "failed":
                notifier.send("failed", "Transfer failed", "A local file transfer could not be completed.", record["id"])
        for device_id in await self.sockets.connected_device_ids():
            await self.sockets.send_to(device_id, {"type": "transfer.updated", "data": self.public_record(record, device_id)})

    async def upload_one(self, upload: UploadFile, batch_id: str, source_id: str, destination_id: str) -> dict[str, Any]:
        transfer_id = str(uuid4())
        now = utc_now()
        self.database.create_transfer({"id": transfer_id, "batch_id": batch_id, "filename": upload.filename or "", "original_filename": upload.filename or "", "storage_name": f"{transfer_id}.part", "file_size": 0, "sha256": "", "source_device_id": source_id, "destination_device_id": destination_id, "direction": "upload", "upload_progress": 0, "download_progress": 0, "transfer_speed": 0, "status": "receiving", "created_at": now})
        cancelled = asyncio.Event()
        self.cancel_flags[transfer_id] = cancelled
        async def update_progress(size: int, speed: float) -> None:
            self.database.update_transfer(transfer_id, file_size=max(size, upload.size or 0), upload_progress=min(99.9, size / max(upload.size or size, 1) * 100), transfer_speed=speed, status="receiving")

        try:
            destination = self.database.get_device(destination_id)
            if not destination:
                raise ValueError("Destination device is not registered")
            name, storage_name, size, digest = await self.storage.save_upload(upload, transfer_id, destination["device_type"], update_progress, cancelled.is_set)
            record = self.database.update_transfer(transfer_id, filename=name, original_filename=name, storage_name=storage_name, file_size=size, sha256=digest, upload_progress=100, status="ready", transfer_speed=0)
            if record: await self.emit(record)
            return record or {}
        except InterruptedError:
            record = self.database.update_transfer(transfer_id, status="cancelled", error="Transfer cancelled", transfer_speed=0)
            if record: await self.emit(record)
            raise
        except OverflowError as exc:
            record = self.database.update_transfer(transfer_id, status="failed", error=str(exc), transfer_speed=0)
            if record: await self.emit(record)
            raise
        except Exception as exc:
            record = self.database.update_transfer(transfer_id, status="failed", error=str(exc)[:500], transfer_speed=0)
            if record: await self.emit(record)
            raise
        finally:
            self.cancel_flags.pop(transfer_id, None)

    def create_upload_session(self, filename: str, size: int, batch_id: str, source_id: str, destination_id: str) -> dict[str, Any]:
        original = safe_filename(filename)
        if size < 0 or size > self.storage.max_file_bytes:
            raise OverflowError(f"File exceeds configured limit of {self.storage.max_file_bytes} bytes")
        transfer_id = str(uuid4())
        now = utc_now()
        self.database.create_transfer({"id": transfer_id, "batch_id": batch_id, "filename": original, "original_filename": original, "storage_name": f"{transfer_id}{Path(original).suffix[:24]}", "file_size": size, "sha256": "", "source_device_id": source_id, "destination_device_id": destination_id, "direction": "upload", "upload_progress": 0, "download_progress": 0, "transfer_speed": 0, "status": "queued", "created_at": now})
        return self.database.get_transfer(transfer_id) or {}

    async def receive_stream(self, transfer_id: str, chunks: AsyncIterator[bytes]) -> dict[str, Any]:
        record = self.database.get_transfer(transfer_id)
        if not record:
            raise LookupError("Transfer not found")
        if record["status"] != "queued":
            raise RuntimeError("Transfer content has already started or was cancelled")
        destination = self.database.get_device(record["destination_device_id"])
        if not destination:
            raise LookupError("Destination device is not registered")
        self.database.update_transfer(transfer_id, status="receiving")
        record = self.database.get_transfer(transfer_id)
        if record: await self.emit(record)
        cancelled = asyncio.Event()
        self.cancel_flags[transfer_id] = cancelled
        last_reported = 0
        last_time = time.monotonic()

        async def update_progress(size: int, speed: float) -> None:
            nonlocal last_reported, last_time
            total = max(record["file_size"], 1)
            updated = self.database.update_transfer(transfer_id, upload_progress=min(99.9, size / total * 100), transfer_speed=speed, status="receiving")
            now = time.monotonic()
            if updated and (size - last_reported >= 256 * 1024 or now - last_time >= .25):
                await self.emit(updated)
                last_reported, last_time = size, now

        try:
            filename, storage_name, size, digest = await self.storage.save_stream(record["original_filename"], transfer_id, destination["device_type"], chunks, record["file_size"], update_progress, cancelled.is_set)
            updated = self.database.update_transfer(transfer_id, filename=filename, original_filename=filename, storage_name=storage_name, file_size=size, sha256=digest, upload_progress=100, transfer_speed=0, status="ready", error=None)
            if updated: await self.emit(updated)
            return updated or {}
        except InterruptedError:
            updated = self.database.update_transfer(transfer_id, status="cancelled", error="Transfer cancelled", transfer_speed=0)
            if updated: await self.emit(updated)
            raise
        except Exception as exc:
            updated = self.database.update_transfer(transfer_id, status="failed", error=str(exc)[:500], transfer_speed=0)
            if updated: await self.emit(updated)
            raise
        finally:
            self.cancel_flags.pop(transfer_id, None)

    def cancel(self, transfer_id: str) -> dict[str, Any] | None:
        flag = self.cancel_flags.get(transfer_id)
        if flag:
            flag.set()
        return self.database.update_transfer(transfer_id, status="cancelled", error="Transfer cancelled", transfer_speed=0)

    async def download_chunks(self, transfer: dict[str, Any], viewer_id: str) -> AsyncIterator[bytes]:
        path = self.storage.resolve(transfer["storage_name"])
        total = transfer["file_size"]
        started = time.monotonic()
        sent = 0
        digest = hashlib.sha256()
        complete = False
        cancelled = asyncio.Event()
        self.cancel_flags[transfer["id"]] = cancelled
        record = self.database.update_transfer(transfer["id"], status="active", transfer_speed=0)
        if record: await self.emit(record)
        try:
            with path.open("rb") as source:
                while chunk := await asyncio.to_thread(source.read, 1024 * 1024):
                    if cancelled.is_set():
                        return
                    sent += len(chunk)
                    digest.update(chunk)
                    speed = sent / max(time.monotonic() - started, 0.001)
                    record = self.database.update_transfer(transfer["id"], download_progress=min(99.9, sent / total * 100) if total else 100, transfer_speed=speed, status="active")
                    if record and (sent % (256 * 1024) < 1024 or sent == total): await self.emit(record)
                    yield chunk
            if cancelled.is_set():
                return
            if digest.hexdigest() != transfer["sha256"]:
                record = self.database.update_transfer(transfer["id"], status="failed", error="Stored file failed SHA-256 verification", transfer_speed=0)
                if record: await self.emit(record)
                raise OSError("Stored file failed SHA-256 verification")
            complete = True
            record = self.database.update_transfer(transfer["id"], download_progress=100, transfer_speed=0, status="completed", completed_at=utc_now(), error=None)
            if record: await self.emit(record)
        except asyncio.CancelledError:
            self.database.update_transfer(transfer["id"], status="cancelled", error="Download connection closed", transfer_speed=0)
            raise
        finally:
            self.cancel_flags.pop(transfer["id"], None)
            if not complete:
                current = self.database.get_transfer(transfer["id"])
                if current and current["status"] == "active":
                    record = self.database.update_transfer(transfer["id"], status="cancelled", error="Download connection closed", transfer_speed=0)
                    if record: await self.emit(record)
