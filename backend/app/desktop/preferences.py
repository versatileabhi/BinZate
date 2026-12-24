from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import RLock


def default_download_dir() -> Path:
    return Path.home() / "Downloads" / "BinZate"


@dataclass
class DesktopPreferences:
    start_with_windows: bool = False
    launch_minimized: bool = True
    minimize_to_tray: bool = True
    notifications_enabled: bool = True
    download_dir: str = ""
    legacy_storage_dirs: list[str] | None = None
    max_upload_bytes: int = 5 * 1024**3
    theme: str = "dark"
    windows_ca_trust_prompted: bool = False

    @classmethod
    def load(cls, path: Path, default_storage: Path, max_upload_bytes: int) -> "DesktopPreferences":
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                allowed = {key: raw[key] for key in cls.__dataclass_fields__ if key in raw}
                result = cls(**allowed)
            except (ValueError, TypeError, OSError):
                result = cls()
        else:
            result = cls(download_dir=str(default_storage), max_upload_bytes=max_upload_bytes)
        if not result.download_dir:
            result.download_dir = str(default_storage)
        result.download_dir = str(Path(result.download_dir).expanduser().resolve())
        if result.legacy_storage_dirs is None:
            result.legacy_storage_dirs = []
        result.max_upload_bytes = max(1, int(result.max_upload_bytes))
        if result.theme not in {"dark", "light", "system"}:
            result.theme = "dark"
        return result

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        content = json.dumps(asdict(self), indent=2) + "\n"
        fd, temporary = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)


class PreferenceStore:
    def __init__(self, path: Path, preferences: DesktopPreferences):
        self.path, self.value = path, preferences
        self.lock = RLock()

    def update(self, **values) -> DesktopPreferences:
        with self.lock:
            for key, value in values.items():
                if hasattr(self.value, key):
                    setattr(self.value, key, value)
            self.value.save(self.path)
            return self.value

    def snapshot(self) -> dict:
        with self.lock:
            return asdict(self.value)
