from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def set_startup(enabled: bool, executable: Path | None = None, entrypoint: Path | None = None, launch_minimized: bool = True) -> bool:
    if os.name != "nt":
        return False
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
        if enabled:
            target = executable or Path(sys.executable)
            if getattr(sys, "frozen", False):
                command = subprocess.list2cmdline([str(target), *( ["--minimized"] if launch_minimized else [] )])
            else:
                entry = entrypoint or Path(__file__).resolve().parents[2] / "desktop_entry.py"
                command = subprocess.list2cmdline([str(target), str(entry), *( ["--minimized"] if launch_minimized else [] )])
            winreg.SetValueEx(key, "BinZate", 0, winreg.REG_SZ, command)
            return True
        try:
            winreg.DeleteValue(key, "BinZate")
        except FileNotFoundError:
            pass
        return False


def is_startup_enabled() -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            winreg.QueryValueEx(key, "BinZate")
            return True
    except FileNotFoundError:
        return False
