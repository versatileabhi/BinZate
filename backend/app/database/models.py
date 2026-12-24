from __future__ import annotations

from typing import Any

TRANSFER_FIELDS = ("id", "batch_id", "filename", "original_filename", "storage_name", "file_size", "sha256", "source_device_id", "destination_device_id", "direction", "upload_progress", "download_progress", "transfer_speed", "status", "created_at", "completed_at", "error")


def transfer_row(row: Any) -> dict[str, Any]:
    result = dict(row)
    return result
