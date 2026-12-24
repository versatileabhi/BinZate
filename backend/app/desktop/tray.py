from __future__ import annotations

import ctypes
import os
import subprocess
import webbrowser
from pathlib import Path

from PIL import Image, ImageDraw
import pystray
from app.desktop.certificates import trust_ca_for_current_user


def application_icon(size: int = 64, running: bool = True) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((3, 3, size - 4, size - 4), radius=size // 4, fill=(25, 29, 34, 255), outline=(72, 86, 99, 255), width=2)
    draw.rounded_rectangle((size * .27, size * .20, size * .60, size * .79), radius=size * .06, fill=(72, 137, 244, 255))
    draw.polygon([(size * .60, size * .34), (size * .80, size * .50), (size * .60, size * .66)], fill=(113, 183, 173, 255))
    color = (82, 195, 139, 255) if running else (159, 119, 119, 255)
    draw.ellipse((size * .68, size * .68, size * .89, size * .89), fill=color, outline=(25, 29, 34, 255), width=2)
    return image


class TrayApplication:
    def __init__(self, runtime):
        self.runtime = runtime
        self.icon = pystray.Icon("BinZate", application_icon(running=runtime.running), "BinZate — Starting", self._menu())
        runtime.tray = self.icon

    def _paired_devices(self):
        devices = self.runtime.database.list_devices()
        paired = [device for device in devices if device.get("paired_at") and not device.get("revoked_at")]
        if not paired:
            return [pystray.MenuItem("No paired devices", lambda: None, enabled=False)]
        return [pystray.MenuItem(f"{device['name']} · {'Online' if self.runtime.app.state.websocket_manager.is_connected(device['id']) else 'Offline'}", lambda: None, enabled=False) for device in paired[:10]]

    def _menu(self):
        return pystray.Menu(
            pystray.MenuItem("Open BinZate", lambda icon, item: self.runtime.open_dashboard()),
            pystray.MenuItem(lambda item: f"Connection: {'Running' if self.runtime.running else 'Stopped'}", lambda icon, item: None, enabled=False),
            pystray.MenuItem("Paired Devices", pystray.Menu(lambda: self._paired_devices())),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Start Server", lambda icon, item: self.runtime.start_server(), enabled=lambda item: not self.runtime.running),
            pystray.MenuItem("Stop Server", lambda icon, item: self.runtime.stop_server(), enabled=lambda item: self.runtime.running),
            pystray.MenuItem("Restart Server", lambda icon, item: self.runtime.restart_server()),
            pystray.MenuItem("Settings", lambda icon, item: self.runtime.open_dashboard(settings=True)),
            pystray.MenuItem("Show LAN Access Token", self._show_lan_access_token),
            pystray.MenuItem("Trust Certificate in Windows", self._trust_ca),
            pystray.MenuItem("Open CA Certificate Folder", self._open_ca),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit BinZate", self._exit),
        )

    def _show_lan_access_token(self, icon=None, item=None):
        """Reveal the active admin token only in the signed-in desktop session."""
        token = self.runtime.app.state.access_token
        copied = False
        if os.name == "nt":
            try:
                result = subprocess.run(
                    ["clip.exe"],
                    input=token,
                    text=True,
                    capture_output=True,
                    check=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                copied = result.returncode == 0
            except OSError:
                copied = False
            suffix = "\n\nThe token was copied to the clipboard." if copied else "\n\nClipboard copy was unavailable; you can still read the token above."
            ctypes.windll.user32.MessageBoxW(
                None,
                f"LAN access token:\n\n{token}{suffix}\n\nUse it only on a device you are pairing with BinZate.",
                "BinZate LAN Access Token",
                0x40,
            )

    def _open_ca(self, icon, item):
        if os.name == "nt":
            os.startfile(self.runtime.certificates.ca_certificate.parent)

    def _trust_ca(self, icon, item):
        if trust_ca_for_current_user(self.runtime.certificates.ca_certificate):
            self.runtime.preferences.update(windows_ca_trust_prompted=True)
            self.runtime.notifier.send("certificate", "Certificate trusted", "Windows can now verify BinZate's HTTPS certificate.", "trusted")

    def _exit(self, icon, item):
        self.runtime.exit()
        icon.stop()

    def run(self):
        self.icon.run()
