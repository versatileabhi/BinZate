from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from typing import AsyncIterator, Awaitable, Callable
from uuid import uuid4

from fastapi import UploadFile

from app.utils.file_utils import safe_filename


ProgressCallback = Callable[[int, float], Awaitable[None]]


class StorageService:
    def __init__(self, root: Path, max_file_bytes: int, temp_ttl_seconds: int) -> None:
        self.root = root
        self.legacy_roots: list[Path] = []
        self.max_file_bytes = max_file_bytes
        self.temp_ttl_seconds = temp_ttl_seconds
        self.incoming = root / "Incoming"
        self.outgoing = root / "Outgoing"
        self.temporary = root / "Temporary"
        for directory in (self.incoming, self.outgoing, self.temporary):
            directory.mkdir(parents=True, exist_ok=True)
        self.cleanup_expired_temporary()

    def cleanup_expired_temporary(self) -> int:
        cutoff = time.time() - self.temp_ttl_seconds
        removed = 0
        temporary_directories = [self.temporary, *(root / "Temporary" for root in self.legacy_roots)]
        for directory in temporary_directories:
            for path in directory.glob("*.part"):
                try:
                    if path.stat().st_mtime < cutoff:
                        path.unlink(missing_ok=True)
                        removed += 1
                except OSError:
                    continue
        return removed

    async def save_upload(self, upload: UploadFile, transfer_id: str, destination_type: str, on_progress: ProgressCallback, is_cancelled: Callable[[], bool]) -> tuple[str, str, int, str]:
        async def chunks() -> AsyncIterator[bytes]:
            while chunk := await upload.read(1024 * 1024):
                yield chunk
        try:
            return await self.save_stream(upload.filename or "", transfer_id, destination_type, chunks(), upload.size, on_progress, is_cancelled)
        finally:
            await upload.close()

    async def save_stream(self, original_name: str, transfer_id: str, destination_type: str, chunks: AsyncIterator[bytes], expected_size: int | None, on_progress: ProgressCallback, is_cancelled: Callable[[], bool]) -> tuple[str, str, int, str]:
        original = safe_filename(original_name)
        extension = Path(original).suffix[:24]
        storage_name = f"{transfer_id}{extension}"
        directory = self.incoming if destination_type == "laptop" else self.outgoing
        final_path = (directory / storage_name).resolve()
        if final_path.parent != directory.resolve():
            raise ValueError("Invalid storage path")
        partial_path = self.temporary / f"{transfer_id}.part"
        digest = hashlib.sha256()
        total = 0
        started = time.monotonic()
        try:
            with partial_path.open("xb") as output:
                async for chunk in chunks:
                    if is_cancelled():
                        raise InterruptedError("Transfer cancelled")
                    total += len(chunk)
                    if total > self.max_file_bytes:
                        raise OverflowError(f"File exceeds configured limit of {self.max_file_bytes} bytes")
                    output.write(chunk)
                    digest.update(chunk)
                    elapsed = max(time.monotonic() - started, 0.001)
                    await on_progress(total, total / elapsed)
            if expected_size is not None and total != expected_size:
                raise ValueError("Uploaded byte count did not match the registered file size")
            if is_cancelled():
                raise InterruptedError("Transfer cancelled")
            os.replace(partial_path, final_path)
            return original, storage_name, total, digest.hexdigest()
        except BaseException:
            partial_path.unlink(missing_ok=True)
            raise

    def resolve(self, storage_name: str) -> Path:
        if Path(storage_name).name != storage_name or storage_name in {"", ".", ".."}:
            raise ValueError("Invalid stored file reference")
        directories = [self.incoming, self.outgoing]
        for old_root in self.legacy_roots:
            directories.extend((old_root / "Incoming", old_root / "Outgoing"))
        for directory in directories:
            candidate = (directory / storage_name).resolve()
            if candidate.parent == directory.resolve() and candidate.is_file():
                return candidate
        raise FileNotFoundError("Transferred file is no longer present")
