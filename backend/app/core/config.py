from __future__ import annotations

import os
import secrets
import subprocess
import getpass
from dataclasses import dataclass
from pathlib import Path


def default_data_dir() -> Path:
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return root / "BinZate"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "binzate"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    max_upload_bytes: int = 5 * 1024**3
    temp_ttl_seconds: int = 24 * 60 * 60
    access_token: str | None = None
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    allow_test_clients: bool = False
    pairing_ttl_seconds: int = 180
    storage_dir_override: Path | None = None
    desktop_mode: bool = False
    frontend_dir: Path | None = None
    server_port: int = 8000
    https_enabled: bool = False
    public_hostname: str | None = None
    desktop_manager: object | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = Path(os.environ.get("BINZATE_DATA_DIR", default_data_dir())).expanduser().resolve()
        max_bytes = int(os.environ.get("BINZATE_MAX_UPLOAD_BYTES", 5 * 1024**3))
        ttl = int(os.environ.get("BINZATE_TEMP_TTL_SECONDS", 24 * 60 * 60))
        pairing_ttl = int(os.environ.get("BINZATE_PAIRING_TTL_SECONDS", 180))
        if max_bytes <= 0 or ttl <= 0:
            raise ValueError("Upload size and temporary file lifetime must be positive")
        if not 30 <= pairing_ttl <= 900:
            raise ValueError("Pairing challenge lifetime must be between 30 and 900 seconds")
        origins = tuple(o.strip() for o in os.environ.get("BINZATE_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip())
        token = os.environ.get("BINZATE_ACCESS_TOKEN") or None
        return cls(data_dir=data_dir, max_upload_bytes=max_bytes, temp_ttl_seconds=ttl, access_token=token, cors_origins=origins, pairing_ttl_seconds=pairing_ttl)

    @property
    def storage_dir(self) -> Path:
        if self.storage_dir_override:
            return self.storage_dir_override.expanduser().resolve()
        return Path(os.environ.get("BINZATE_STORAGE_DIR", self.data_dir / "BinZate Storage")).expanduser().resolve()

    @property
    def database_path(self) -> Path:
        return self.data_dir / "binzate.sqlite3"

    def get_or_create_token(self) -> str:
        if self.access_token:
            return self.access_token
        self.data_dir.mkdir(parents=True, exist_ok=True)
        token_path = self.data_dir / ".access-token"
        if token_path.exists():
            token = token_path.read_text(encoding="utf-8").strip()
            if token:
                self._protect_token_file(token_path)
                return token
        token = secrets.token_urlsafe(32)
        temp = token_path.with_suffix(".tmp")
        temp.write_text(token + "\n", encoding="utf-8")
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, token_path)
        self._protect_token_file(token_path)
        return token

    @staticmethod
    def _protect_token_file(path: Path) -> None:
        if os.name == "nt":
            result = subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"{getpass.getuser()}:(R,W)"], capture_output=True, check=False)
            if result.returncode:
                raise PermissionError("Could not restrict the BinZate access token to the current Windows user")
        else:
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
