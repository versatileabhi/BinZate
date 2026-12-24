# PyInstaller production bundle. Run after `npm run build` from the backend directory.
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

HERE = Path(SPECPATH).resolve()
ROOT = HERE.parent
frontend = ROOT / "frontend" / "dist"
icon = HERE / "assets" / "binzate.ico"

a = Analysis(
    [str(HERE / "desktop_entry.py")],
    pathex=[str(HERE)],
    binaries=[],
    datas=[(str(frontend), "frontend/dist"), (str(icon), "assets")],
    hiddenimports=(collect_submodules("uvicorn") + collect_submodules("zeroconf") + collect_submodules("pystray") + ["winotify", "ifaddr"]),
    hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=["tkinter.test"], noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BinZate", debug=False, bootloader_ignore_signals=False, strip=False, upx=True, console=False, icon=str(icon))
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=True, upx_exclude=[], name="BinZate")
