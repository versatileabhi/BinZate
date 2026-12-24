from __future__ import annotations

import hashlib
from starlette.websockets import WebSocketDisconnect
from app.database.database import Database


def upload(client, auth, devices, files):
    source, destination = devices
    return client.post("/api/transfers", headers=auth, data={"source_device_id": source["id"], "destination_device_id": destination["id"]}, files=files)


def test_health_and_authentication(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert client.get("/api/transfers").status_code == 401


def test_private_lan_cors_allows_raw_upload_preflight(client):
    response = client.options("/api/transfers/demo/content?device_id=device-source-0001", headers={"Origin": "http://10.0.0.8:5173", "Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "authorization,content-type"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://10.0.0.8:5173"
    assert "PUT" in response.headers["access-control-allow-methods"]


def test_upload_download_sha256_and_completion(client, auth, devices):
    content = b"actual transfer bytes" * 8000
    response = upload(client, auth, devices, [("files", ("notes.txt", content, "text/plain"))])
    assert response.status_code == 200, response.text
    transfer = response.json()["transfers"][0]
    assert transfer["status"] == "ready"
    assert transfer["file"]["sizeBytes"] == len(content)
    assert transfer["sha256"] == hashlib.sha256(content).hexdigest()
    transfer_id = transfer["id"]

    not_accepted = client.get(f"/api/transfers/{transfer_id}/download", headers=auth, params={"device_id": devices[1]["id"]})
    assert not_accepted.status_code == 409
    accepted = client.post(f"/api/transfers/{transfer_id}/accept", headers=auth, json={"device_id": devices[1]["id"]})
    assert accepted.status_code == 200
    downloaded = client.get(f"/api/transfers/{transfer_id}/download", headers=auth, params={"device_id": devices[1]["id"]})
    assert downloaded.status_code == 200
    assert downloaded.content == content
    assert downloaded.headers["x-content-sha256"] == hashlib.sha256(content).hexdigest()
    assert client.get(f"/api/transfers/{transfer_id}", headers=auth).json()["status"] == "completed"


def test_multiple_file_uploads(client, auth, devices):
    response = upload(client, auth, devices, [("files", ("one.pdf", b"pdf data", "application/pdf")), ("files", ("two.zip", b"zip data", "application/zip"))])
    assert response.status_code == 200, response.text
    result = response.json()
    assert len(result["transfers"]) == 2
    assert {item["file"]["name"] for item in result["transfers"]} == {"one.pdf", "two.zip"}
    assert len({item["batchId"] for item in result["transfers"]}) == 1


def test_raw_upload_session_streams_large_bytes_and_notifies(client, auth, devices, app):
    payload = (bytes(range(251)) * 6000)[:1_400_000]
    source, destination = devices
    created = client.post("/api/transfers/sessions", headers=auth, json={"source_device_id": source["id"], "destination_device_id": destination["id"], "files": [{"name": "large photo.bin", "size": len(payload)}]})
    assert created.status_code == 200, created.text
    transfer_id = created.json()["transfers"][0]["id"]
    uploaded = client.put(f"/api/transfers/{transfer_id}/content", headers={**auth, "Content-Type": "application/octet-stream"}, params={"device_id": source["id"]}, content=payload)
    assert uploaded.status_code == 202, uploaded.text
    record = uploaded.json()
    assert record["status"] == "ready"
    assert record["progress"] == 100
    assert record["sha256"] == hashlib.sha256(payload).hexdigest()
    assert app.state.storage.resolve(app.state.database.get_transfer(transfer_id)["storage_name"]).read_bytes() == payload


def test_invalid_path_filename_is_rejected(client, auth, devices):
    response = upload(client, auth, devices, [("files", ("../escape.txt", b"no", "text/plain"))])
    assert response.status_code == 400
    assert "filename" in response.json()["detail"].lower()


def test_oversized_file_is_rejected_and_partial_is_removed(client, auth, devices, app):
    response = upload(client, auth, devices, [("files", ("large.bin", b"x" * (2 * 1024 * 1024 + 1), "application/octet-stream"))])
    assert response.status_code == 413
    assert list(app.state.storage.temporary.glob("*.part")) == []


def test_cancel_and_history_persistence(client, auth, devices, app_settings, app):
    response = upload(client, auth, devices, [("files", ("keep.txt", b"persist", "text/plain"))])
    transfer_id = response.json()["transfers"][0]["id"]
    cancelled = client.post(f"/api/transfers/{transfer_id}/cancel", headers=auth, json={"device_id": devices[0]["id"]})
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    new_database = Database(app_settings.database_path)
    persisted = new_database.get_transfer(transfer_id)
    assert persisted and persisted["status"] == "cancelled"
    # Clearing records does not remove successfully stored files.
    path = app.state.storage.resolve(persisted["storage_name"])
    assert path.read_bytes() == b"persist"


def test_device_access_and_transfer_actions_are_scoped(client, auth, devices):
    response = upload(client, auth, devices, [("files", ("scope.txt", b"x", "text/plain"))])
    transfer_id = response.json()["transfers"][0]["id"]
    outsider = client.post(f"/api/transfers/{transfer_id}/accept", headers=auth, json={"device_id": "device-outsider-01"})
    assert outsider.status_code == 403
    assert client.get("/api/devices", headers=auth).json()["devices"]


def test_websocket_auth_and_real_transfer_update(client, auth, devices):
    with client.websocket_connect("/ws/transfers") as websocket:
        websocket.send_json({"type": "auth", "token": "test-token", "deviceId": devices[0]["id"]})
        assert websocket.receive_json()["type"] == "auth.ok"
        response = upload(client, auth, devices, [("files", ("live.bin", b"actual websocket update", "application/octet-stream"))])
        assert response.status_code == 200
        first = websocket.receive_json()
        while first.get("type") != "transfer.updated":
            first = websocket.receive_json()
        assert first["type"] == "transfer.updated"
        assert first["data"]["file"]["name"] == "live.bin"


def test_websocket_disconnect_cleans_device_presence(client, auth, devices, app):
    device_id = devices[0]["id"]
    with client.websocket_connect("/ws/transfers") as websocket:
        websocket.send_json({"type": "auth", "token": "test-token", "deviceId": device_id})
        assert websocket.receive_json()["type"] == "auth.ok"
        assert app.state.websocket_manager.is_connected(device_id)
    assert not app.state.websocket_manager.is_connected(device_id)


def test_wrong_token_and_unregistered_websocket_are_rejected(client, devices):
    try:
        with client.websocket_connect("/ws/transfers") as websocket:
            websocket.send_json({"type": "auth", "token": "wrong", "deviceId": devices[0]["id"]})
            websocket.receive_json()
            assert False, "Expected socket authentication failure"
    except WebSocketDisconnect:
        pass
