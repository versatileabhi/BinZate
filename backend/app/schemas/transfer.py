from __future__ import annotations

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class DeviceRegistration(BaseModel):
    id: str = Field(min_length=8, max_length=80, pattern=r"^[A-Za-z0-9._:-]+$")
    name: str = Field(min_length=1, max_length=80)
    type: Literal["laptop", "phone"]


class TransferAction(BaseModel):
    device_id: str = Field(min_length=8, max_length=80)


class UploadFileSpec(BaseModel):
    name: str = Field(min_length=1, max_length=240)
    size: int = Field(ge=0)


class UploadSessionRequest(BaseModel):
    source_device_id: str = Field(min_length=8, max_length=80)
    destination_device_id: str = Field(min_length=8, max_length=80)
    files: list[UploadFileSpec] = Field(min_length=1, max_length=50)


class DeviceInfo(BaseModel):
    id: str
    name: str
    type: str
    last_active_at: datetime
    connected: bool


class TransferInfo(BaseModel):
    id: str
    batch_id: str
    filename: str
    original_filename: str
    file_size: int
    sha256: str
    source_device_id: str
    destination_device_id: str
    direction: str
    upload_progress: float
    download_progress: float
    transfer_speed: float
    status: str
    created_at: datetime
    completed_at: datetime | None
    error: str | None
