# BinZate Windows desktop runtime

## Run from source

Build the React production frontend once, then start the Python desktop process. No Vite process is needed while BinZate is running:

```powershell
cd C:\Users\Sarvadnya\Downloads\BinZate\frontend
npm ci
npm run build

cd ..\backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe desktop_entry.py
```

On the first interactive start, BinZate asks whether to trust its local CA in the current Windows user's Root store. This uses `certutil -user`; it does not request machine-wide trust or administrator access. Declining leaves the server on HTTPS and the browser will show a certificate warning until the root is trusted. There is no HTTP fallback. The tray's **Trust Certificate in Windows** menu item can repeat the prompt.

The usual address is `https://<COMPUTERNAME>.local:8765`. The backend serves the Vite production output and REST routes from this origin; `/ws/transfers` uses WSS. A private `_binzate._tcp.local` record advertises the same port. Browsers cannot enumerate arbitrary mDNS services, so BinZate continues to save the laptop endpoint and offers **Devices → Reconnect here** when the address has changed.

Closing the browser tab/window leaves the Python process and tray running. Use **Exit BinZate** in the tray to stop the application. **Stop Server** pauses only network service; **Start Server** or **Restart Server** can recover it. An unexpected backend exit is monitored and restarted with a short backoff.

## Certificates and trust

The first launch generates these files under `%LOCALAPPDATA%\BinZate\certificates`:

- `binzate-local-ca.crt`: public root certificate to install on devices.
- `binzate-local-ca-key.pem`: private CA key. BinZate restricts this file to the current Windows user with an explicit ACL.
- `binzate-server.crt` and `binzate-server-key.pem`: the HTTPS server certificate and private key, also ACL protected.

The server certificate contains the stable `<COMPUTERNAME>.local` name, the Windows hostname, `localhost`, loopback addresses, and local interface IPs available at generation. It is valid for about 397 days and is renewed when fewer than 30 days remain or the SAN set changes. The CA is renewed before its ten-year expiry. A CA renewal changes the trust root: reinstall the replacement `binzate-local-ca.crt` on every browser device. Old completed files and transfer records are not part of certificate renewal.

### Windows

The first-run prompt installs the CA in the current-user Trusted Root store only. It can be removed during clean uninstall. For manual management, use `certmgr.msc` → **Trusted Root Certification Authorities**. Chrome's certificate verifier consumes explicitly installed current-user roots on Windows; see the [Chrome Root Store FAQ](https://chromium.googlesource.com/chromium/src/net/%2B/HEAD/data/ssl/chrome_root_store/faq.md) and [Microsoft's certificate store overview](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/local-machine-and-current-user-certificate-stores).

### Android browser

1. Copy `binzate-local-ca.crt` to the phone using USB or another transfer method you already trust. The file is public, but it grants trust to certificates signed by this private CA, so verify that it came from your laptop.
2. In Android Settings, open **Security & privacy** (the exact label varies by vendor), then **More security settings** → **Encryption & credentials** → **Install a certificate** → **CA certificate**. Select the file and confirm Android's warning. Android may require a screen lock.
3. In Chrome 134 or newer, `chrome://certificate-manager` can show certificate management. Then open BinZate's HTTPS URL and confirm Chrome reports a valid secure connection.

Android and browser versions can differ. Chrome for Android has used the Chrome Certificate Verifier/Chrome Root Store since Chrome 115; its documentation says explicitly managed trust decisions are considered for TCP TLS, while the exact platform integration can vary. BinZate uses TCP HTTPS, but user CA installation must be checked on the target phone. Do not bypass a certificate interstitial as a normal setup step. If Chrome does not trust the installed root on a particular device, secure browser pairing cannot be claimed on that device until an approved trust path is established. See the [Chromium certificate verifier guidance](https://chromium.googlesource.com/chromium/src/net/%2B/HEAD/data/ssl/chrome_root_store/faq.md) and [Android Network Security Configuration documentation](https://developer.android.com/privacy-and-security/security-config). Android app trust configuration applies to future native BinZate clients; it does not automatically change Chrome browser trust.

## Startup and settings

### Retrieve the LAN access token

In the Windows system tray, open **Show LAN Access Token**. BinZate displays the active token in a local Windows dialog and copies it to the clipboard. Paste it into the **Laptop access token** field in the dashboard's connect panel on the laptop. After that browser is registered, **Devices → Pair new device** is available. The tray action uses the in-memory token currently accepted by the running server; it does not write the token to logs or expose it through a network endpoint.

For source/development runs, `backend\run.py --show-token` reads or creates the token in the same `%LOCALAPPDATA%\BinZate\.access-token` location. The packaged desktop app does not accept that development flag; use its tray action.

In the app's **Settings**, enable **Start with Windows**. BinZate writes only the current user's `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` entry. **Launch minimized** controls that entry's `--minimized` argument. Disable the option in Settings to remove it, or run:

```powershell
& "$env:LOCALAPPDATA\Programs\BinZate\BinZate.exe" --unregister-startup
```

The installer can also create the optional startup entry. Clean uninstall removes it and BinZate's current-user CA root. It preserves `%LOCALAPPDATA%\BinZate` settings/database/keys and the configured download directory, including completed transfers.

Settings allow changing the incoming/outgoing storage root, max file size, startup behavior, notification preference, and theme. New installations default storage to `%USERPROFILE%\Downloads\BinZate`. Existing Milestone 3 storage roots remain read-compatible and are recorded as legacy roots so transfer-history downloads still resolve after migration. Temporary `.part` files are age-cleaned; completed files are not deleted when history is cleared or the app is uninstalled.

## Build the installer

Install Inno Setup 6 on the build machine, then run:

```powershell
cd C:\Users\Sarvadnya\Downloads\BinZate
.\installer\build-installer.ps1
```

The script builds React, bundles Python with PyInstaller, and compiles `installer\BinZate.iss`. Expected output: `dist-installer\BinZate-Setup.exe`. The installer is per-user under `%LOCALAPPDATA%\Programs\BinZate` and leaves user data and received files in place during uninstall.

## Development mode

`backend\run.py` remains HTTP-only on port 8000 for tests and development. It is explicitly unencrypted and must stay on a trusted private LAN. The desktop entrypoint does not silently fall back to this mode if certificate generation or HTTPS startup fails.

