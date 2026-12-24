from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ.setdefault("BINZATE_DATA_DIR", str(Path(tempfile.gettempdir()) / "binzate-test-import-data"))

import pytest
from fastapi.testclient import TestClient
from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def app_settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", access_token="test-token", max_upload_bytes=2 * 1024 * 1024, allow_test_clients=True)


@pytest.fixture
def app(app_settings):
    return create_app(app_settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth():
    return {"Authorization": "Bearer test-token"}


@pytest.fixture
def devices(client, auth):
    source = {"id": "device-source-0001", "name": "Windows laptop", "type": "laptop"}
    destination = {"id": "device-phone-0001", "name": "Android phone", "type": "phone"}
    client.post("/api/devices/register", headers=auth, json=source).raise_for_status()
    client.post("/api/devices/register", headers=auth, json=destination).raise_for_status()
    return source, destination
