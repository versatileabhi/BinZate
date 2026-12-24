from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from .models import TRANSFER_FIELDS


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15, isolation_level="DEFERRED")
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=15000")
        return connection

    def initialize(self) -> None:
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, device_type TEXT NOT NULL,
                    last_active_at TEXT NOT NULL, platform TEXT NOT NULL DEFAULT 'browser',
                    credential_hash TEXT, paired_at TEXT, last_ip TEXT, revoked_at TEXT
                );
                CREATE TABLE IF NOT EXISTS pairing_challenges (
                    id TEXT PRIMARY KEY, challenge_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL, status TEXT NOT NULL, request_id TEXT, device_name TEXT,
                    device_type TEXT, platform TEXT, device_id TEXT, credential_hash TEXT
                );
                CREATE TABLE IF NOT EXISTS transfers (
                    id TEXT PRIMARY KEY, batch_id TEXT NOT NULL, filename TEXT NOT NULL,
                    original_filename TEXT NOT NULL, storage_name TEXT NOT NULL,
                    file_size INTEGER NOT NULL, sha256 TEXT NOT NULL,
                    source_device_id TEXT NOT NULL, destination_device_id TEXT NOT NULL,
                    direction TEXT NOT NULL CHECK(direction IN ('upload','download')),
                    upload_progress REAL NOT NULL DEFAULT 0, download_progress REAL NOT NULL DEFAULT 0,
                    transfer_speed REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL CHECK(status IN ('queued','receiving','ready','active','paused','completed','failed','cancelled')),
                    created_at TEXT NOT NULL, completed_at TEXT, error TEXT,
                    FOREIGN KEY(source_device_id) REFERENCES devices(id),
                    FOREIGN KEY(destination_device_id) REFERENCES devices(id)
                );
                CREATE INDEX IF NOT EXISTS ix_transfers_created ON transfers(created_at DESC);
                CREATE INDEX IF NOT EXISTS ix_transfers_status ON transfers(status);
                CREATE INDEX IF NOT EXISTS ix_transfers_devices ON transfers(source_device_id, destination_device_id);
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(devices)")}
            migrations = {
                "platform": "TEXT NOT NULL DEFAULT 'browser'", "credential_hash": "TEXT",
                "paired_at": "TEXT", "last_ip": "TEXT", "revoked_at": "TEXT",
            }
            for name, declaration in migrations.items():
                if name not in columns:
                    db.execute(f"ALTER TABLE devices ADD COLUMN {name} {declaration}")

    def upsert_device(self, device_id: str, name: str, device_type: str, last_active_at: str) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO devices(id,name,device_type,last_active_at) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name, device_type=excluded.device_type, last_active_at=excluded.last_active_at", (device_id, name, device_type, last_active_at))

    def update_device_seen(self, device_id: str, last_active_at: str, last_ip: str | None = None) -> None:
        with self.connect() as db:
            db.execute("UPDATE devices SET last_active_at=?,last_ip=COALESCE(?,last_ip) WHERE id=? AND revoked_at IS NULL", (last_active_at,last_ip,device_id))

    def get_device(self, device_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM devices WHERE id=?", (device_id,)).fetchone()
            return dict(row) if row else None

    def list_devices(self) -> list[dict[str, Any]]:
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM devices ORDER BY name COLLATE NOCASE")]

    def create_pairing(self, values: dict[str, Any]) -> None:
        with self.connect() as db:
            db.execute("UPDATE pairing_challenges SET status='expired' WHERE status IN ('waiting','requested') AND expires_at<=?", (values['created_at'],))
            db.execute("INSERT INTO pairing_challenges(id,challenge_hash,created_at,expires_at,status) VALUES(?,?,?,?, 'waiting')", (values['id'], values['challenge_hash'], values['created_at'], values['expires_at']))

    def get_pairing(self, challenge_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM pairing_challenges WHERE id=?", (challenge_id,)).fetchone()
            return dict(row) if row else None

    def submit_pairing(self, challenge_id: str, challenge_hash: str, request_id: str, name: str, kind: str, platform: str, now: str) -> bool:
        with self.connect() as db:
            cursor = db.execute("UPDATE pairing_challenges SET status='requested',request_id=?,device_name=?,device_type=?,platform=? WHERE id=? AND challenge_hash=? AND status='waiting' AND expires_at>?", (request_id, name, kind, platform, challenge_id, challenge_hash, now))
            return cursor.rowcount == 1

    def decide_pairing(self, challenge_id: str, approve: bool, now: str, device_id: str | None = None, credential_hash: str | None = None) -> bool:
        with self.connect() as db:
            status = 'approved' if approve else 'rejected'
            cursor = db.execute("UPDATE pairing_challenges SET status=?,device_id=?,credential_hash=? WHERE id=? AND status='requested' AND expires_at>?", (status, device_id, credential_hash, challenge_id, now))
            return cursor.rowcount == 1

    def set_pairing_status(self, challenge_id: str, status: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE pairing_challenges SET status=? WHERE id=? AND status IN ('waiting','requested')", (status, challenge_id))

    def list_pending_pairings(self, now: str) -> list[dict[str, Any]]:
        with self.connect() as db:
            db.execute("UPDATE pairing_challenges SET status='expired' WHERE status IN ('waiting','requested') AND expires_at<=?", (now,))
            return [dict(row) for row in db.execute("SELECT id,device_name,device_type,platform,created_at,expires_at FROM pairing_challenges WHERE status='requested' AND expires_at>? ORDER BY created_at", (now,))]

    def pair_device(self, device_id: str, name: str, kind: str, platform: str, credential_hash: str, now: str, ip: str) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO devices(id,name,device_type,last_active_at,platform,credential_hash,paired_at,last_ip,revoked_at) VALUES(?,?,?,?,?,?,?,?,NULL) ON CONFLICT(id) DO UPDATE SET name=excluded.name,device_type=excluded.device_type,last_active_at=excluded.last_active_at,platform=excluded.platform,credential_hash=excluded.credential_hash,paired_at=excluded.paired_at,last_ip=excluded.last_ip,revoked_at=NULL", (device_id,name,kind,now,platform,credential_hash,now,ip))

    def approve_pairing_atomic(self, challenge_id: str, device_id: str, credential_hash: str, now: str, ip: str) -> dict[str, Any] | None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM pairing_challenges WHERE id=? AND status='requested' AND expires_at>?", (challenge_id,now)).fetchone()
            if not row:
                return None
            db.execute("INSERT INTO devices(id,name,device_type,last_active_at,platform,credential_hash,paired_at,last_ip,revoked_at) VALUES(?,?,?,?,?,?,?,?,NULL)", (device_id,row['device_name'],row['device_type'],now,row['platform'] or 'browser',credential_hash,now,ip))
            db.execute("UPDATE pairing_challenges SET status='approved',device_id=?,credential_hash=? WHERE id=?", (device_id,credential_hash,challenge_id))
            return dict(row)

    def get_device_by_credential_hash(self, credential_hash: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM devices WHERE credential_hash=? AND revoked_at IS NULL", (credential_hash,)).fetchone()
            return dict(row) if row else None

    def rename_device(self, device_id: str, name: str) -> bool:
        with self.connect() as db:
            cursor = db.execute("UPDATE devices SET name=? WHERE id=? AND revoked_at IS NULL", (name,device_id))
            return cursor.rowcount == 1

    def revoke_device(self, device_id: str, now: str) -> bool:
        with self.connect() as db:
            cursor = db.execute("UPDATE devices SET revoked_at=?,credential_hash=NULL WHERE id=? AND revoked_at IS NULL", (now,device_id))
            return cursor.rowcount == 1

    def rotate_device_credential(self, device_id: str, credential_hash: str, now: str, ip: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE devices SET credential_hash=?,last_active_at=?,last_ip=? WHERE id=? AND revoked_at IS NULL", (credential_hash,now,ip,device_id))

    def create_transfer(self, values: dict[str, Any]) -> None:
        fields = [field for field in TRANSFER_FIELDS if field in values]
        with self.connect() as db:
            db.execute(f"INSERT INTO transfers ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})", tuple(values[field] for field in fields))

    def update_transfer(self, transfer_id: str, **values: Any) -> dict[str, Any] | None:
        allowed = set(TRANSFER_FIELDS) - {"id", "created_at", "batch_id", "source_device_id", "destination_device_id", "direction"}
        changes = {key: value for key, value in values.items() if key in allowed}
        with self.connect() as db:
            if changes:
                db.execute(f"UPDATE transfers SET {','.join(f'{key}=?' for key in changes)} WHERE id=?", (*changes.values(), transfer_id))
            row = db.execute("SELECT * FROM transfers WHERE id=?", (transfer_id,)).fetchone()
            return dict(row) if row else None

    def get_transfer(self, transfer_id: str) -> dict[str, Any] | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM transfers WHERE id=?", (transfer_id,)).fetchone()
            return dict(row) if row else None

    def list_transfers(self, search: str = "", limit: int = 250) -> list[dict[str, Any]]:
        query = "SELECT * FROM transfers"
        params: list[Any] = []
        if search:
            query += " WHERE filename LIKE ? OR original_filename LIKE ? OR status LIKE ?"
            params.extend([f"%{search}%"] * 3)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(max(1, min(limit, 1000)))
        with self.connect() as db:
            return [dict(row) for row in db.execute(query, params)]

    def fail_stale_transfers(self, before: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE transfers SET status='failed', error='Transfer interrupted by service restart', transfer_speed=0 WHERE status IN ('queued','receiving','active','paused') AND created_at < ?", (before,))
