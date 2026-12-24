from __future__ import annotations

import argparse
import ctypes
import logging
import os
import re
import sys
import traceback
from pathlib import Path

from app.desktop.instance import SingleInstance
from app.desktop.lifecycle import DesktopRuntime
from app.desktop.certificates import remove_ca_from_current_user, trust_ca_for_current_user
from app.core.config import Settings
from app.desktop.startup import set_startup
from app.desktop.tray import TrayApplication


def configure_startup_logging() -> Path:
    """Write startup and runtime diagnostics to the per-user data directory."""
    log_path = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BinZate" / "logs" / "startup.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=log_path,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        encoding="utf-8",
        force=True,
    )
    logging.info("BinZate startup diagnostics initialized")
    return log_path


def _redact_diagnostics(value: str) -> str:
    """Keep traceback context while removing common credential-shaped values."""
    value = re.sub(r"(?im)(authorization\s*[:=]\s*)(?:bearer\s+)?[^\r\n,;]+", r"\1[REDACTED]", value)
    value = re.sub(
        r"(?i)(api[_ -]?key|(?:auth|access|refresh)?[_ -]?token|password|secret|private[_ -]?key)\s*([:=])\s*([^\s,;]+)",
        r"\1\2[REDACTED]",
        value,
    )
    return re.sub(
        r"-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----",
        "[REDACTED PRIVATE KEY]",
        value,
        flags=re.DOTALL,
    )


def main() -> int:
    configure_startup_logging()
    parser = argparse.ArgumentParser(description="BinZate secure Windows desktop runtime")
    parser.add_argument("--minimized", action="store_true", help="Start in the system tray without opening a browser")
    parser.add_argument("--unregister-startup", action="store_true", help="Remove the current-user Windows startup entry")
    parser.add_argument("--remove-ca", action="store_true", help="Remove BinZate's CA from the current-user Windows Root store")
    parser.add_argument("--trust-ca", action="store_true", help="Show the explicit Windows CA trust prompt")
    args = parser.parse_args()
    lock = None
    runtime = None
    try:
        if args.unregister_startup:
            set_startup(False)
        if args.remove_ca:
            remove_ca_from_current_user(Settings.from_env().data_dir / "certificates" / "binzate-local-ca.crt")
        if args.unregister_startup or args.remove_ca:
            return 0
        lock = SingleInstance()
        if not lock.acquire():
            if os.name == "nt":
                ctypes.windll.user32.MessageBoxW(None, "BinZate is already running in the system tray.", "BinZate", 0x40)
            return 0
        runtime = DesktopRuntime(open_on_start=not args.minimized)
        if not runtime.start_server():
            return 2
        if args.trust_ca or (not args.minimized and not runtime.preferences.value.windows_ca_trust_prompted):
            trusted = trust_ca_for_current_user(runtime.certificates.ca_certificate)
            runtime.preferences.update(windows_ca_trust_prompted=True)
            if not trusted:
                runtime.notifier.send("certificate", "Certificate trust needed", "Use the tray menu to trust the BinZate CA before opening its secure dashboard.", "trust-needed")
        if not args.minimized and runtime.open_on_start:
            runtime.open_dashboard()
        TrayApplication(runtime).run()
        return 0
    except Exception as exc:
        full_traceback = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__, chain=True))
        logging.error("BinZate desktop startup failed; complete exception chain follows:\n%s", _redact_diagnostics(full_traceback))
        if os.name == "nt":
            ctypes.windll.user32.MessageBoxW(None, f"BinZate could not start securely.\n\n{exc}\n\nDiagnostics: {Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'BinZate' / 'logs' / 'startup.log'}\n\nNo HTTP fallback was started.", "BinZate startup error", 0x10)
        return 2
    finally:
        if runtime:
            runtime.exit()
        if lock:
            lock.close()


if __name__ == "__main__":
    raise SystemExit(main())
