from __future__ import annotations

import hashlib
import uuid
from concurrent.futures import ThreadPoolExecutor


def make_request(client, auth, created):
    challenge = created.json()
    request_id = str(uuid.uuid4())
    payload = {"challenge_id": challenge["challenge_id"], "challenge": challenge["challenge"], "request_id": request_id, "device_name": "Pixel 9", "device_type": "phone", "platform": "Android Chrome"}
    response = client.post("/api/pairing/request", json=payload)
    return challenge, payload, response


def test_pairing_issues_persistent_device_credential(client, auth):
    challenge, payload, response = make_request(client, auth, client.post("/api/pairing/create", headers=auth))
    assert response.status_code == 200
    approved = client.post("/api/pairing/approve", headers=auth, json={"challenge_id": challenge["challenge_id"]})
    assert approved.status_code == 200
    issued = client.get(f"/api/pairing/status/{challenge['challenge_id']}", params={"challenge": challenge["challenge"]}).json()
    credential = issued["credential"]
    assert issued["status"] == "approved" and credential
    assert client.get(f"/api/pairing/status/{challenge['challenge_id']}", params={"challenge": challenge["challenge"]}).json()["credential"] is None
    database = client.app.state.database
    device = database.get_device(issued["device_id"])
    assert device["credential_hash"] == hashlib.sha256(credential.encode()).hexdigest()
    assert credential != device["credential_hash"]
    assert client.get("/api/devices", headers={"Authorization": f"Bearer {credential}"}).status_code == 200


def test_pairing_challenge_is_single_use_and_approval_controls_issue(client, auth):
    challenge, payload, first = make_request(client, auth, client.post("/api/pairing/create", headers=auth))
    assert first.status_code == 200
    assert client.post("/api/pairing/request", json=payload).status_code == 409
    assert client.post("/api/pairing/approve", headers=auth, json={"challenge_id": challenge["challenge_id"]}).status_code == 200
    status = client.get(f"/api/pairing/status/{challenge['challenge_id']}", params={"challenge": challenge["challenge"]}).json()
    assert status["credential"]


def test_invalid_pairing_challenge_rejected(client):
    response = client.post("/api/pairing/request", json={"challenge_id": str(uuid.uuid4()), "challenge": "x" * 32, "request_id": str(uuid.uuid4()), "device_name": "Phone", "device_type": "phone", "platform": "Android"})
    assert response.status_code == 404


def test_revocation_invalidates_persistent_credential(client, auth):
    challenge, _, _ = make_request(client, auth, client.post("/api/pairing/create", headers=auth))
    client.post("/api/pairing/approve", headers=auth, json={"challenge_id": challenge["challenge_id"]}).raise_for_status()
    issued = client.get(f"/api/pairing/status/{challenge['challenge_id']}", params={"challenge": challenge["challenge"]}).json()
    headers = {"Authorization": f"Bearer {issued['credential']}"}
    assert client.get("/api/devices", headers=headers).status_code == 200
    assert client.delete(f"/api/devices/{issued['device_id']}", headers=auth).status_code == 200
    assert client.get("/api/devices", headers=headers).status_code == 401


def test_pairing_rejection_does_not_issue_credential(client, auth):
    challenge, _, _ = make_request(client, auth, client.post("/api/pairing/create", headers=auth))
    rejected = client.post("/api/pairing/reject", headers=auth, json={"challenge_id": challenge["challenge_id"]})
    assert rejected.status_code == 200
    status = client.get(f"/api/pairing/status/{challenge['challenge_id']}", params={"challenge": challenge["challenge"]}).json()
    assert status["status"] == "rejected"


def test_expired_challenge_rejected(app_settings):
    import time
    from fastapi.testclient import TestClient
    app_settings = app_settings.__class__(**{**app_settings.__dict__, "pairing_ttl_seconds": 1})
    with TestClient(__import__("app.main", fromlist=["create_app"]).create_app(app_settings)) as client:
        auth = {"Authorization": "Bearer test-token"}
        created = client.post("/api/pairing/create", headers=auth).json()
        time.sleep(1.05)
        status = client.get(f"/api/pairing/status/{created['challenge_id']}", params={"challenge": created["challenge"]})
        assert status.json()["status"] == "expired"


def test_credential_rotation_and_revoked_websocket_rejected(client, auth):
    challenge, _, _ = make_request(client, auth, client.post("/api/pairing/create", headers=auth))
    client.post("/api/pairing/approve", headers=auth, json={"challenge_id": challenge["challenge_id"]}).raise_for_status()
    issued = client.get(f"/api/pairing/status/{challenge['challenge_id']}", params={"challenge": challenge["challenge"]}).json()
    credential = issued["credential"]
    rotated = client.post("/api/auth/refresh", headers={"Authorization": f"Bearer {credential}"})
    assert rotated.status_code == 200
    next_credential = rotated.json()["credential"]
    assert client.get("/api/devices", headers={"Authorization": f"Bearer {credential}"}).status_code == 401
    assert client.get("/api/devices", headers={"Authorization": f"Bearer {next_credential}"}).status_code == 200
    from fastapi import WebSocketDisconnect
    with client.websocket_connect("/ws/transfers") as ws:
        ws.send_json({"type": "auth", "token": next_credential, "deviceId": issued["device_id"]})
        assert ws.receive_json()["type"] == "auth.ok"
        client.delete(f"/api/devices/{issued['device_id']}", headers=auth).raise_for_status()
        disconnected = False
        for _ in range(4):
            try:
                ws.receive_json()
            except WebSocketDisconnect:
                disconnected = True
                break
        assert disconnected, "revoked device websocket should be closed immediately"
    with client.websocket_connect("/ws/transfers") as ws:
        ws.send_json({"type": "auth", "token": next_credential, "deviceId": issued["device_id"]})
        try:
            ws.receive_json()
            assert False, "revoked credential must not authenticate a new websocket"
        except WebSocketDisconnect:
            pass


def test_concurrent_approvals_create_only_one_device(client, auth):
    challenge, _, _ = make_request(client, auth, client.post("/api/pairing/create", headers=auth))
    def approve():
        return client.post("/api/pairing/approve", headers=auth, json={"challenge_id": challenge["challenge_id"]}).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda _: approve(), range(2)))
    assert sorted(statuses) == [200, 409]
    assert len([device for device in client.app.state.database.list_devices() if device.get("paired_at")]) == 1


def test_paired_credential_survives_backend_restart(app_settings):
    from fastapi.testclient import TestClient
    from app.main import create_app
    settings = app_settings
    with TestClient(create_app(settings)) as first:
        auth = {"Authorization": "Bearer test-token"}
        challenge, _, _ = make_request(first, auth, first.post("/api/pairing/create", headers=auth))
        first.post("/api/pairing/approve", headers=auth, json={"challenge_id": challenge["challenge_id"]}).raise_for_status()
        issued = first.get(f"/api/pairing/status/{challenge['challenge_id']}", params={"challenge": challenge["challenge"]}).json()
        credential = issued["credential"]
    with TestClient(create_app(settings)) as restarted:
        response = restarted.get("/api/devices", headers={"Authorization": f"Bearer {credential}"})
        assert response.status_code == 200
        assert any(device["id"] == issued["device_id"] for device in response.json()["devices"])

