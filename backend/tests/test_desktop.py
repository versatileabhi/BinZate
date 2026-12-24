from __future__ import annotations

import asyncio
import json
import socket
import ssl
import sys
import types
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import uvicorn
import desktop_entry
from cryptography import x509
from websockets.sync.client import connect as websocket_connect

from app.core.config import Settings
from app.desktop.certificates import CertificateManager
from app.desktop.instance import SingleInstance
from app.desktop.lifecycle import DesktopRuntime
from app.desktop.preferences import DesktopPreferences
from app.desktop.startup import is_startup_enabled, set_startup
from app.desktop import tray as tray_module
from app.desktop.tray import TrayApplication, application_icon
from desktop_entry import _redact_diagnostics


def test_certificate_generation_san_and_expiry_renewal(tmp_path):
    manager = CertificateManager(tmp_path / "certificates", "binzate-test.local")
    first = manager.ensure()
    cert = x509.load_pem_x509_certificate(first.server_certificate.read_bytes())
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    names = set(san.get_values_for_type(x509.DNSName))
    assert {"binzate-test.local", "localhost"}.issubset({name.lower() for name in names})
    assert x509.load_pem_x509_certificate(first.ca_certificate.read_bytes()).subject == cert.issuer
    expired_now = first.expires_at + timedelta(days=1)
    renewed = manager.ensure(expired_now)
    assert renewed.renewed
    assert renewed.expires_at > expired_now


def test_preferences_are_atomic_and_keep_new_fields(tmp_path):
    path = tmp_path / "settings.json"
    preferences = DesktopPreferences.load(path, tmp_path / "Downloads" / "BinZate", 1234)
    preferences.notifications_enabled = False
    preferences.save(path)
    reloaded = DesktopPreferences.load(path, tmp_path / "other", 4567)
    assert reloaded.notifications_enabled is False
    assert Path(reloaded.download_dir) == (tmp_path / "Downloads" / "BinZate").resolve()


def test_duplicate_instance_mutex_prevention():
    name = f"Local\\BinZate.Tests.{uuid.uuid4()}"
    first, second = SingleInstance(name), SingleInstance(name)
    try:
        assert first.acquire()
        assert not second.acquire()
    finally:
        second.close()
        first.close()
    third = SingleInstance(name)
    assert third.acquire()
    third.close()


def test_tray_icon_has_distinct_running_status():
    running, stopped = application_icon(running=True), application_icon(running=False)
    assert running.size == stopped.size == (64, 64)
    assert running.getpixel((49, 49)) != stopped.getpixel((49, 49))


def test_tray_reveals_active_token_locally_and_copies_it_without_logging(monkeypatch, caplog):
    token = "local-test-lan-token"
    copied = []
    displayed = []
    runtime = types.SimpleNamespace(app=types.SimpleNamespace(state=types.SimpleNamespace(access_token=token)))
    tray = TrayApplication.__new__(TrayApplication)
    tray.runtime = runtime
    monkeypatch.setattr(tray_module.subprocess, "run", lambda command, **kwargs: (copied.append((command, kwargs["input"])) or types.SimpleNamespace(returncode=0)))
    monkeypatch.setattr(tray_module.ctypes, "windll", types.SimpleNamespace(user32=types.SimpleNamespace(MessageBoxW=lambda *args: displayed.append(args))), raising=False)

    tray._show_lan_access_token()

    assert copied == [(["clip.exe"], token)]
    assert token in displayed[0][1]
    assert "copied to the clipboard" in displayed[0][1]
    assert token not in caplog.text


def test_startup_diagnostics_redact_credentials_but_keep_traceback_context():
    text = _redact_diagnostics(
        "ValueError: auth_token=secret123; Authorization: Bearer full-token-value\n-----BEGIN PRIVATE KEY-----\nprivate-data\n-----END PRIVATE KEY-----"
    )
    assert "ValueError" in text
    assert "[REDACTED]" in text
    assert "secret123" not in text
    assert "full-token-value" not in text
    assert "private-data" not in text


def test_duplicate_instance_path_shows_notice_without_unbound_ctypes(monkeypatch, tmp_path):
    messages = []

    class ExistingInstance:
        def __init__(self):
            self.closed = False

        def acquire(self):
            return False

        def close(self):
            self.closed = True

    instance = ExistingInstance()
    user32 = types.SimpleNamespace(MessageBoxW=lambda *args: messages.append(args))
    monkeypatch.setattr(desktop_entry, "configure_startup_logging", lambda: tmp_path / "startup.log")
    monkeypatch.setattr(desktop_entry, "SingleInstance", lambda: instance)
    monkeypatch.setattr(desktop_entry.ctypes, "windll", types.SimpleNamespace(user32=user32), raising=False)
    monkeypatch.setattr(sys, "argv", ["desktop_entry.py", "--minimized"])

    assert desktop_entry.main() == 0
    assert instance.closed
    assert len(messages) == 1
    assert "already running" in messages[0][1]


def test_uvicorn_default_formatter_fails_without_console_stream_but_desktop_logging_does_not(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    with pytest.raises(ValueError, match="formatter 'default'"):
        uvicorn.Config("app:app")
    config = uvicorn.Config("app:app", log_config=None)
    config.configure_logging()


def test_https_frontend_api_wss_and_graceful_lifecycle(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("<html>BinZate desktop</html>", encoding="utf-8")
    settings = Settings(data_dir=tmp_path / "user-data", access_token="desktop-test-token", allow_test_clients=True)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    runtime = DesktopRuntime(open_on_start=False, base_settings=settings, port=port, frontend_dir=frontend)
    assert runtime.start_server(notify=False)
    assert runtime.server is not None and runtime.server.config.log_config is None
    base = f"https://localhost:{port}"
    try:
        context = ssl.create_default_context(cafile=str(runtime.certificates.ca_certificate))
        response = httpx.get(base + "/", verify=context, timeout=5)
        assert response.status_code == 200 and "BinZate desktop" in response.text
        health = httpx.get(base + "/api/health", verify=context, timeout=5).json()
        assert health["secure"] is True and health["transport"] == "local-https"
        auth = {"Authorization": "Bearer desktop-test-token"}
        registered = httpx.post(base + "/api/devices/register", headers=auth, json={"id": "desktop-device-0001", "name": "BinZate laptop", "type": "laptop"}, verify=context, timeout=5)
        assert registered.status_code == 200
        with websocket_connect(f"wss://localhost:{port}/ws/transfers", ssl=context, open_timeout=5) as ws:
            ws.send(json.dumps({"type": "auth", "token": "desktop-test-token", "deviceId": "desktop-device-0001"}))
            assert json.loads(ws.recv())["type"] == "auth.ok"
    finally:
        runtime.stop_server(notify=False)
    assert not runtime.running
    runtime.exit()


def test_startup_registration_is_current_user_and_removable(monkeypatch, tmp_path):
    values = {}
    class Key:
        def __enter__(self): return self
        def __exit__(self, *_): return False
    fake = types.SimpleNamespace(
        HKEY_CURRENT_USER=object(), KEY_SET_VALUE=2, KEY_QUERY_VALUE=1, REG_SZ=1,
        CreateKeyEx=lambda *args: Key(),
        SetValueEx=lambda key, name, reserved, kind, value: values.__setitem__(name, value),
        OpenKey=lambda *args: Key(),
        QueryValueEx=lambda key, name: (values[name], 1) if name in values else (_ for _ in ()).throw(FileNotFoundError()),
        DeleteValue=lambda key, name: values.pop(name),
    )
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr("app.desktop.startup.os.name", "nt")
    assert set_startup(True, executable=Path("C:/Program Files/BinZate.exe"), launch_minimized=True)
    assert "--minimized" in values["BinZate"]
    assert is_startup_enabled()
    set_startup(False)
    assert not is_startup_enabled()
