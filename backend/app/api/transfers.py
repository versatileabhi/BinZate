from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse

from app.api.dependencies import current_database, current_service, require_auth, require_registered_device
from app.schemas.transfer import TransferAction, UploadSessionRequest
from app.utils.file_utils import safe_filename

router = APIRouter(prefix="/api/transfers", tags=["transfers"], dependencies=[Depends(require_auth)])


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()

def require_actor(request: Request, device_id: str) -> None:
    authenticated_device = getattr(request.state, "auth_device_id", None)
    if authenticated_device and authenticated_device != device_id:
        raise HTTPException(status_code=403, detail="Credential is not valid for this device")


@router.post("/sessions")
async def create_upload_sessions(payload: UploadSessionRequest, request: Request, database=Depends(current_database), service=Depends(current_service)):
    require_actor(request, payload.source_device_id)
    if payload.source_device_id == payload.destination_device_id:
        raise HTTPException(status_code=400, detail="Source and destination must be different devices")
    require_registered_device(database, payload.source_device_id)
    require_registered_device(database, payload.destination_device_id)
    try:
        files = [(safe_filename(item.name), item.size) for item in payload.files]
        if any(size > service.storage.max_file_bytes for _, size in files):
            raise OverflowError(f"File exceeds configured limit of {service.storage.max_file_bytes} bytes")
        batch_id = uuid4().hex
        records = [service.create_upload_session(name, size, batch_id, payload.source_device_id, payload.destination_device_id) for name, size in files]
        for record in records: await service.emit(record)
        return {"batchId": batch_id, "transfers": [service.public_record(record, payload.source_device_id) for record in records]}
    except OverflowError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/{transfer_id}/content", status_code=202)
async def stream_upload_content(transfer_id: str, request: Request, device_id: str, database=Depends(current_database), service=Depends(current_service)):
    require_actor(request, device_id)
    record = database.get_transfer(transfer_id)
    if not record:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if record["source_device_id"] != device_id:
        raise HTTPException(status_code=403, detail="Only the source device can upload this content")
    try:
        updated = await service.receive_stream(transfer_id, request.stream())
        return service.public_record(updated, device_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OverflowError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("")
async def upload_files(
    request: Request,
    files: Annotated[list[UploadFile], File(description="One or more files; streamed to local storage")],
    source_device_id: Annotated[str, Form(min_length=8, max_length=80)],
    destination_device_id: Annotated[str, Form(min_length=8, max_length=80)],
    database=Depends(current_database), service=Depends(current_service),
):
    require_actor(request, source_device_id)
    if not files:
        raise HTTPException(status_code=400, detail="Choose at least one file")
    if source_device_id == destination_device_id:
        raise HTTPException(status_code=400, detail="Source and destination must be different devices")
    require_registered_device(database, source_device_id)
    require_registered_device(database, destination_device_id)
    batch_id = uuid4().hex
    results = []
    try:
        for upload in files:
            record = await service.upload_one(upload, batch_id, source_device_id, destination_device_id)
            results.append(service.public_record(record, source_device_id))
    except OverflowError as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except InterruptedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"batchId": batch_id, "transfers": results}


@router.get("")
def list_transfers(request: Request, search: str = Query(default="", max_length=120), limit: int = Query(default=250, ge=1, le=1000), database=Depends(current_database), service=Depends(current_service)):
    actor = getattr(request.state, "auth_device_id", None)
    records = database.list_transfers(search, limit)
    if actor:
        records = [record for record in records if actor in {record["source_device_id"], record["destination_device_id"]}]
    return {"transfers": [service.public_record(record) for record in records]}


@router.get("/{transfer_id}")
def get_transfer(transfer_id: str, request: Request, database=Depends(current_database), service=Depends(current_service)):
    record = database.get_transfer(transfer_id)
    if not record:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if getattr(request.state, "auth_device_id", None) and request.state.auth_device_id not in {record["source_device_id"], record["destination_device_id"]}:
        raise HTTPException(status_code=403, detail="Transfer does not belong to this device")
    return service.public_record(record)


@router.post("/{transfer_id}/accept")
async def accept_transfer(transfer_id: str, payload: TransferAction, request: Request, database=Depends(current_database), service=Depends(current_service)):
    require_actor(request, payload.device_id)
    record = database.get_transfer(transfer_id)
    if not record:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if record["destination_device_id"] != payload.device_id:
        raise HTTPException(status_code=403, detail="Only the destination device can accept this transfer")
    if record["status"] != "ready":
        raise HTTPException(status_code=409, detail=f"Transfer cannot be accepted from status {record['status']}")
    record = database.update_transfer(transfer_id, status="active", error=None)
    if record: await service.emit(record)
    return service.public_record(record or {})


@router.post("/{transfer_id}/reject")
async def reject_transfer(transfer_id: str, payload: TransferAction, request: Request, database=Depends(current_database), service=Depends(current_service)):
    require_actor(request, payload.device_id)
    record = database.get_transfer(transfer_id)
    if not record:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if record["destination_device_id"] != payload.device_id:
        raise HTTPException(status_code=403, detail="Only the destination device can reject this transfer")
    if record["status"] not in {"ready", "queued"}:
        raise HTTPException(status_code=409, detail="Transfer is no longer awaiting acceptance")
    record = database.update_transfer(transfer_id, status="cancelled", error="Rejected by destination")
    if record: await service.emit(record)
    return service.public_record(record or {})


@router.get("/{transfer_id}/download")
async def download_transfer(transfer_id: str, device_id: str, request: Request, database=Depends(current_database), service=Depends(current_service)):
    require_actor(request, device_id)
    record = database.get_transfer(transfer_id)
    if not record:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if record["destination_device_id"] != device_id:
        raise HTTPException(status_code=403, detail="Only the destination device can download this file")
    if record["status"] not in {"active", "completed"}:
        raise HTTPException(status_code=409, detail="Accept this transfer before downloading")
    try:
        path = service.storage.resolve(record["storage_name"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    return StreamingResponse(service.download_chunks(record, device_id), media_type="application/octet-stream", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(record['filename'])}", "Content-Length": str(record["file_size"]), "X-Content-SHA256": record["sha256"], "Cache-Control": "no-store"})


@router.post("/{transfer_id}/cancel")
async def cancel_transfer(transfer_id: str, payload: TransferAction, request: Request, database=Depends(current_database), service=Depends(current_service)):
    require_actor(request, payload.device_id)
    record = database.get_transfer(transfer_id)
    if not record:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if payload.device_id not in {record["source_device_id"], record["destination_device_id"]}:
        raise HTTPException(status_code=403, detail="This device is not part of the transfer")
    if record["status"] in {"completed", "cancelled", "failed"}:
        raise HTTPException(status_code=409, detail=f"Transfer is already {record['status']}")
    record = service.cancel(transfer_id)
    if record: await service.emit(record)
    return service.public_record(record or {})


@router.get("/{transfer_id}/checksum")
def get_checksum(transfer_id: str, request: Request, database=Depends(current_database)):
    record = database.get_transfer(transfer_id)
    if not record:
        raise HTTPException(status_code=404, detail="Transfer not found")
    if getattr(request.state, "auth_device_id", None) and request.state.auth_device_id not in {record["source_device_id"], record["destination_device_id"]}:
        raise HTTPException(status_code=403, detail="Transfer does not belong to this device")
    return {"transferId": transfer_id, "sha256": record["sha256"], "fileSize": record["file_size"], "status": record["status"]}
