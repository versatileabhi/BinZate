# BinZate

BinZate shares files between browsers on a private local network. The API and UI are development-stage software; HTTP traffic is not encrypted and the service must not be exposed to the public internet.

## Backend

Use Python 3.12 or later. From PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --show-token
.\.venv\Scripts\python.exe run.py
```

The token command prints a random temporary laptop setup and pairing administration token. It is stored in the operating system application data folder (Windows: `%LOCALAPPDATA%\BinZate\.access-token`). Do not paste it into a public chat or commit it. The API listens on port `8000`; interactive API documentation is at `http://localhost:8000/docs`.

The database and files are stored outside the source tree under `%LOCALAPPDATA%\BinZate\` by default. Files are organized into `BinZate Storage\Incoming`, `Outgoing`, and `Temporary`. `BINZATE_DATA_DIR`, `BINZATE_STORAGE_DIR`, `BINZATE_MAX_UPLOAD_BYTES`, `BINZATE_TEMP_TTL_SECONDS`, and `BINZATE_CORS_ORIGINS` can override defaults.

## Frontend

```powershell
cd frontend
npm install
npm run dev -- --host 0.0.0.0
```

Open `http://<laptop-LAN-IP>:5173` on the laptop and Android phone. The frontend derives the backend address from the hostname used to open the page and connects to port `8000`. For custom setups, define `VITE_API_BASE_URL` in a local frontend `.env` file. The Vite server accepts private LAN browser origins on port `5173`.

On the laptop, enter the token once to open BinZate. Go to **Devices → Pair new device**, scan the QR code with the Android camera, set a device name, and approve the request on the laptop. The phone keeps a device-specific credential in browser storage and reconnects after a refresh. Use the laptop token on the phone only as a setup fallback if QR pairing is unavailable.

On Windows, allow Node/Vite and Python/Uvicorn through Windows Firewall on the **Private networks** profile when prompted. Keep the Wi-Fi network private and do not create public port forwarding. Router client isolation must be off for the devices to reach one another.

## API and transfer behavior

- `GET /api/health` is unauthenticated and reports service availability.
- Laptop setup and pairing approval use the local temporary token. Phone browsers get their own random 256-bit bearer credential after laptop approval. Only a SHA-256 hash is stored in SQLite. Paired REST requests and `/ws/transfers` accept that device credential; WebSockets also require the matching device ID.
- Pairing challenge codes are random, single-use, expire after `BINZATE_PAIRING_TTL_SECONDS` (default 180 seconds), and are not device credentials. A challenge holder can submit a request; the laptop must approve it. The issued credential is delivered once to the challenge holder and then removed from process memory.
- `/ws/transfers` requires an initial JSON message with `type`, `token`, and `deviceId`. Paired credentials are scoped to their device for transfer operations.
- Uploads use multipart `files`, `source_device_id`, and `destination_device_id` fields.
- Incoming files remain in `ready` until the destination accepts them. The destination can reject or download an accepted transfer.
- Server-side upload and download use bounded chunks. SHA-256 is computed while storing each upload. Transfer history and file data are retained separately.
- Browser device credentials currently live in browser `localStorage`, survive refresh and backend restart, but remain accessible to same-origin browser scripts and profile backups. They are not Android hardware-backed secrets and can be lost when browser site data is cleared. Credentials can be rotated with `POST /api/auth/refresh` or revoked in Devices.

## Pairing and device management

- `POST /api/pairing/create`, `/approve`, `/reject`, and `GET /api/pairing/pending` require the laptop's temporary token.
- `POST /api/pairing/request` and `GET /api/pairing/status/{challenge_id}?challenge=...` are challenge-authorized for the QR holder.
- `GET /api/devices` includes live WebSocket presence, paired date, platform, last authenticated activity, and last IP. `PATCH /api/devices/{id}` renames; `DELETE /api/devices/{id}` revokes and closes its current sockets.
- The backend advertises `_binzate._tcp.local` through Zeroconf. Browser JavaScript cannot enumerate arbitrary mDNS services, so pairing saves the laptop's LAN API endpoint in local storage and reconnects to it after refresh. If the laptop gets a new IP, open its current BinZate page and choose **Devices → Reconnect here**, or scan a fresh QR code.

## Transport security

This build runs in explicitly labelled local HTTP development mode. Authentication does not encrypt pairing challenges, credentials, or file bytes; anyone able to intercept LAN traffic could capture them. Do not use this mode on an untrusted network or expose it through a tunnel/port forward. A practical Windows deployment needs a local CA-issued TLS certificate for a stable laptop hostname, the CA root trusted by Android, and the same HTTPS certificate configured for both Vite and FastAPI (or a local TLS reverse proxy). Until that is installed, pairing URLs stay HTTP and are not presented as encrypted.

## Tests and build

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
cd ..\frontend
npm test
npm run build
```

Backend tests use temporary storage and generated file bytes; they do not read personal files.
