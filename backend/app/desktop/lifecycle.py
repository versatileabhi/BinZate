from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
import time
import webbrowser
from dataclasses import replace
from pathlib import Path

import uvicorn

from app.core.config import Settings
from app.desktop.certificates import CertificateManager
from app.desktop.notifications import WindowsNotifications
from app.desktop.preferences import DesktopPreferences, PreferenceStore, default_download_dir
from app.database.database import Database
from app.main import create_app

logger = logging.getLogger("binzate.desktop")


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parents[3]


class DesktopRuntime:
    def __init__(self, open_on_start: bool = True, base_settings: Settings | None = None, port: int = 8765, frontend_dir: Path | None = None):
        self.entrypoint = project_root() / "desktop_entry.py"
        self.executable = Path(sys.executable)
        base = base_settings or Settings.from_env()
        old_storage = base.storage_dir
        default_storage = default_download_dir() if base_settings is None else base.data_dir / "Downloads" / "BinZate"
        preferences_path = base.data_dir / "settings.json"
        prefs = DesktopPreferences.load(preferences_path, default_storage, base.max_upload_bytes)
        if old_storage.exists() and old_storage.resolve() != Path(prefs.download_dir).resolve():
            legacy = prefs.legacy_storage_dirs or []
            if str(old_storage.resolve()) not in legacy:
                legacy.append(str(old_storage.resolve()))
                prefs.legacy_storage_dirs = legacy
                prefs.save(preferences_path)
        self.preferences = PreferenceStore(preferences_path, prefs)
        self.public_hostname = f"{os.environ.get('COMPUTERNAME', os.uname().nodename if hasattr(os, 'uname') else 'binzate').lower()}.local"
        certificates = CertificateManager(base.data_dir / "certificates", self.public_hostname).ensure()
        self.certificates = certificates
        frontend = frontend_dir or project_root() / "frontend" / "dist"
        if not (frontend / "index.html").is_file():
            raise FileNotFoundError(f"Built BinZate frontend is missing: {frontend}. Run npm run build first.")
        self.settings = replace(base, storage_dir_override=Path(prefs.download_dir), desktop_mode=True, frontend_dir=frontend, server_port=port, https_enabled=True, public_hostname=self.public_hostname, desktop_manager=self)
        self.app = create_app(self.settings, self)
        self.storage = self.app.state.storage
        self.storage.legacy_roots = [Path(path) for path in (prefs.legacy_storage_dirs or [])]
        if old_storage.resolve() != self.storage.root.resolve() and old_storage.exists():
            self.storage.legacy_roots.append(old_storage)
        self.database: Database = self.app.state.database
        self.discovery = self.app.state.discovery
        self.notifier = WindowsNotifications(lambda: self.preferences.value.notifications_enabled)
        self.app.state.notifier = self.notifier
        self.app.state.transfer_service.notifier = self.notifier
        self.open_on_start = open_on_start
        self.server: uvicorn.Server | None = None
        self.server_thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._monitor_stop = threading.Event()
        self._monitor_thread: threading.Thread | None = None
        self.desired_running = False
        self.tray = None

    @property
    def url(self) -> str:
        return f"https://{self.public_hostname}:{self.settings.server_port}/"

    @property
    def running(self) -> bool:
        return bool(self.server and self.server.started and self.server_thread and self.server_thread.is_alive() and not self.server.should_exit)

    def start_server(self, notify: bool = True) -> bool:
        with self._lock:
            if self.running:
                self.desired_running = True
                return True
            self.desired_running = True
            # PyInstaller's windowed bootloader sets sys.stdout/sys.stderr to None.
            # Uvicorn's default dictConfig constructs DefaultFormatter; its base
            # formatter checks sys.stdout.isatty() and fails before binding. The
            # desktop entrypoint already configures a protected per-user log file,
            # so leave Uvicorn attached to that logging hierarchy.
            config = uvicorn.Config(self.app, host="0.0.0.0", port=self.settings.server_port, log_level="warning", access_log=False, log_config=None, ssl_certfile=str(self.certificates.server_certificate), ssl_keyfile=str(self.certificates.server_private_key), ws="websockets")
            server = uvicorn.Server(config)
            thread = threading.Thread(target=lambda: asyncio.run(server.serve()), name="BinZate-HTTPS-API", daemon=True)
            self.server, self.server_thread = server, thread
            thread.start()
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and thread.is_alive() and not server.started:
            time.sleep(0.05)
        if not server.started:
            logger.error("BinZate HTTPS server failed to start")
            return False
        if notify:
            self.notifier.send("server", "BinZate is ready", f"Secure sharing is available at {self.url}", "started")
        self._start_monitor()
        return True

    def stop_server(self, notify: bool = True) -> None:
        with self._lock:
            self.desired_running = False
            server, thread = self.server, self.server_thread
            if server:
                server.should_exit = True
        if thread and thread.is_alive():
            thread.join(timeout=12)
        with self._lock:
            if thread and not thread.is_alive():
                self.server = self.server_thread = None
        if notify:
            self.notifier.send("server", "BinZate paused", "The local transfer service is stopped.", "stopped")

    def restart_server(self) -> bool:
        self.stop_server(notify=False)
        time.sleep(0.2)
        return self.start_server()

    def _start_monitor(self) -> None:
        if self._monitor_thread and self._monitor_thread.is_alive():
            return
        self._monitor_stop.clear()
        self._monitor_thread = threading.Thread(target=self._monitor, name="BinZate-Service-Monitor", daemon=True)
        self._monitor_thread.start()

    def _monitor(self) -> None:
        while not self._monitor_stop.wait(2):
            server, thread = self.server, self.server_thread
            if self.desired_running and server and thread and not thread.is_alive():
                logger.error("BinZate backend stopped unexpectedly; restarting")
                self.notifier.send("server", "BinZate restarted", "The transfer service stopped and is restarting.", "restart")
                delay = 1
                while self.desired_running and not self._monitor_stop.wait(delay):
                    if self.start_server(notify=False):
                        self.notifier.send("server", "BinZate is back", "Secure sharing has reconnected.", "restarted")
                        break
                    delay = min(delay * 2, 30)
            if self.tray:
                self.tray.title = f"BinZate — {'Connected' if self.running else 'Stopped'}"
                try:
                    from app.desktop.tray import application_icon
                    self.tray.icon = application_icon(running=self.running)
                except Exception:
                    pass

    def open_dashboard(self, settings: bool = False) -> None:
        if not self.running and not self.start_server():
            self.notifier.send("server", "BinZate unavailable", "The HTTPS service could not be started.", "failed-start")
            return
        webbrowser.open(self.url + ("?settings" if settings else ""))

    def exit(self) -> None:
        self.desired_running = False
        self._monitor_stop.set()
        self.stop_server(notify=False)
        if self._monitor_thread and self._monitor_thread.is_alive():
            self._monitor_thread.join(timeout=3)

