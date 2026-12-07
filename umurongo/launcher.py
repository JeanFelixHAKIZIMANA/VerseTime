"""Open the projector page full screen on the second display (Windows).

Uses Microsoft Edge or Google Chrome in 'app' mode (no tabs or address bar)
with its own small profile, so the window position is respected. Falls back
to the normal browser when neither is found or on other systems.
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import webbrowser
from pathlib import Path

log = logging.getLogger("umurongo.launcher")


def monitors() -> list[tuple[int, int, int, int, bool]]:
    """(x, y, width, height, is_primary) for each display (Windows only)."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    out = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC,
                              ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    def cb(hmon, hdc, rect, data):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
        r = mi.rcMonitor
        out.append((r.left, r.top, r.right - r.left, r.bottom - r.top, bool(mi.dwFlags & 1)))
        return 1

    user32.EnumDisplayMonitors(None, None, proc(cb), 0)
    return out


def _browser() -> str | None:
    cands = []
    for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"),
                 os.environ.get("LOCALAPPDATA")):
        if base:
            cands += [Path(base) / "Microsoft/Edge/Application/msedge.exe",
                      Path(base) / "Google/Chrome/Application/chrome.exe"]
    return next((str(c) for c in cands if c.exists()), None)


def open_projector(url: str, profile_dir: str | Path | None = None) -> None:
    exe = _browser() if sys.platform == "win32" else None
    if not exe:
        webbrowser.open(url)
        return
    mons = monitors()
    second = next((m for m in mons if not m[4]), None)
    x, y, w, h = (second or (mons[0] if mons else (0, 0, 1280, 720, True)))[:4]
    profile = Path(profile_dir or Path(__file__).resolve().parent.parent / "data" / "projector-browser")
    args = [exe, f"--app={url}", f"--user-data-dir={profile}", "--no-first-run",
            "--disable-features=Translate", f"--window-position={x},{y}", f"--window-size={w},{h}"]
    if second:
        args.append("--start-fullscreen")  # only take over the screen when it is the projector
    try:
        subprocess.Popen(args)
        log.info("projector opened on %s", "second display" if second else "main display")
    except Exception as e:
        log.warning("could not open projector window: %s", e)
        webbrowser.open(url)
