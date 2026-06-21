"""
sensors/sensors.py — Desktop activity sensing module.

Detects idle time, active window title, and time of day.
Unchanged logic from the original sensors.py; moved into the sensors/
package so it's importable as  from sensors.sensors import get_sensor_snapshot.

Win32 calls run on the sensor worker thread (SensorWorker in pet/friren_widget.py)
so they never block the Qt GUI thread.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import datetime
import platform
import time

from core.logger import get_logger

log = get_logger(__name__)

_IS_WINDOWS = platform.system() == "Windows"

if _IS_WINDOWS:
    try:
        import win32gui
        import win32process
        import psutil
        _WIN32_AVAILABLE = True
    except ImportError:
        _WIN32_AVAILABLE = False
        log.warning("pywin32/psutil not installed — window title unavailable. Run: pip install pywin32 psutil")
else:
    _WIN32_AVAILABLE = False
    log.warning("Running on %s — Win32 sensors disabled; stub values returned.", platform.system())


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.wintypes.UINT),
        ("dwTime", ctypes.wintypes.DWORD),
    ]


def get_idle_seconds() -> float:
    if not _IS_WINDOWS:
        return 0.0
    lii = _LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
        raise ctypes.WinError(ctypes.get_last_error())
    current_tick = ctypes.windll.kernel32.GetTickCount64()
    return (current_tick - lii.dwTime) / 1000.0


def get_active_window_title() -> str:
    if not _WIN32_AVAILABLE:
        return "Unknown"
    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return "No active window"
        title = win32gui.GetWindowText(hwnd) or "(no title)"
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            proc_name = psutil.Process(pid).name()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            proc_name = "unknown"
        return f"{title} — {proc_name}"
    except Exception as exc:
        return f"Error: {exc}"


_TIME_BANDS: list[tuple[int, str]] = [
    (5,  "morning"),
    (12, "afternoon"),
    (17, "evening"),
    (21, "night"),
]


def get_time_of_day() -> str:
    hour = datetime.datetime.now().hour
    for start_hour, label in reversed(_TIME_BANDS):
        if hour >= start_hour:
            return label
    return "night"


def get_sensor_snapshot() -> dict:
    return {
        "timestamp":     time.time(),
        "idle_seconds":  get_idle_seconds(),
        "active_window": get_active_window_title(),
        "time_of_day":   get_time_of_day(),
    }
