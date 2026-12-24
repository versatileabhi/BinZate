# BinZate Local Transfer API

Interactive OpenAPI: `http://localhost:8000/docs`. All paths are served by the FastAPI process. This milestone uses unencrypted HTTP/WebSocket on a trusted private LAN; do not port-forward the service or expose it to the internet.

## Authentication

Except health and challenge-holder pairing routes, REST requests require `Authorization: Bearer <token>`. Laptop pairing administration uses the temporary token from `python run.py --show-token`. A paired browser uses its device-specific random credential. Only SHA-256 credential hashes are stored in SQLite. Failed authentication attempts are rate limited per client address. WebSockets use a first message instead of a URL token:

```json
{"type":"auth","token":"<temporary-token>","deviceId":"<registered-browser-id>"}
```

## Pairing and devices

- `POST /api/pairing/create` creates an expiring single-use challenge and QR URL. Laptop token required.
- `POST /api/pairing/request` accepts `challenge_id`, `challenge`, `request_id`, `device_name`, `device_type`, and `platform`.
- `GET /api/pairing/pending`, `POST /api/pairing/approve`, and `/reject` require the laptop token.
- `GET /api/pairing/status/{challenge_id}?challenge=...` exposes the resulting device credential once to the challenge holder after approval.
- `PATCH /api/devices/{device_id}` renames. `DELETE /api/devices/{device_id}` revokes and closes live sessions. `POST /api/auth/refresh` rotates the current paired device credential; `/api/auth/revoke` revokes its own credential.

- `GET /api/devices` returns persisted device metadata and current WebSocket presence.
- `POST /api/devices/register` accepts `{"id":"...","name":"...","type":"laptop|phone"}`.

Browser credentials and the laptop endpoint live in `localStorage`; they persist through refresh and backend restart but are not hardware-backed Android secrets. Browser JavaScript cannot enumerate mDNS services. The backend advertises `_binzate._tcp.local`; a browser saves the LAN endpoint encoded in the QR pairing URL and has a manual **Reconnect here** action after a network address change.

## Transfers

- `POST /api/transfers` accepts multipart fields `source_device_id`, `destination_device_id`, and one or more `files`. Response includes the batch ID and transfer records.
- For live network progress, `POST /api/transfers/sessions` accepts JSON source/destination IDs plus `{name,size}` file metadata, then each file is streamed as a raw body with `PUT /api/transfers/{id}/content?device_id=<source-id>`. The browser reports actual XHR byte progress while the backend incrementally hashes, stores, and broadcasts the byte stream.
- `GET /api/transfers?search=<text>&limit=<n>` lists the SQLite history.
- `GET /api/transfers/{id}` retrieves one record.
- `POST /api/transfers/{id}/accept` and `/reject` require `{"device_id":"<destination-id>"}`.
- `GET /api/transfers/{id}/download?device_id=<destination-id>` streams an accepted file and returns `X-Content-SHA256`.
- `POST /api/transfers/{id}/cancel` accepts `{"device_id":"<source-or-destination-id>"}`.
- `GET /api/transfers/{id}/checksum` returns the stored incremental SHA-256 digest and byte count.
- `WS /ws/transfers` sends `auth.ok`, `transfer.updated`, and `device.updated` events after authentication. Transfer updates include source and destination, file metadata, viewer-relative direction, progress, speed, ETA, and status.

Uploads are written in 1 MiB chunks to unique temporary paths, hashed incrementally, and atomically moved to `Incoming` (laptop destination) or `Outgoing` (phone destination). A per-file size limit defaults to 5 GiB. Expired `.part` files are removed on startup; interrupted database records are retained as failed history. Received files are not removed when history changes.

## Status and progress

Database states: `queued`, `receiving`, `ready`, `active`, `paused`, `completed`, `failed`, and `cancelled`. Files become `ready` after upload and remain there until the destination accepts them. Upload and download progress are recorded independently. `completed` means the destination consumed the full response stream; the client can compare the response digest to the stored checksum.
