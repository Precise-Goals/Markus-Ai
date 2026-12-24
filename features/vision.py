"""Takes one picture of the screen when the user asks about it."""

import ctypes
import io
from ctypes import wintypes

from PIL import ImageGrab


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT), ("work", wintypes.RECT),
                ("flags", wintypes.DWORD)]


def capture() -> bytes:
    """A JPEG of the monitor with the active window. It is never written to disk."""
    picture = ImageGrab.grab(_active_monitor(), all_screens=True)
    longest = 1536 if max(picture.size) > 1920 else 1024  # on a large screen, 1024 leaves text too small to read
    picture.thumbnail((longest, longest))
    file = io.BytesIO()
    picture.save(file, "JPEG", quality=90)
    return file.getvalue()


def _active_monitor() -> tuple:
    """Left, top, right and bottom, in real pixels as ImageGrab counts them."""
    user32 = ctypes.WinDLL("user32")
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = ctypes.c_void_p
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MonitorInfo)]
    info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    before = user32.SetThreadDpiAwarenessContext(-4)  # per monitor: without it, scaled screens report other numbers
    try:
        monitor = user32.MonitorFromWindow(user32.GetForegroundWindow(), 1)  # 1: the main one if no window is active
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            raise OSError("no monitor")
    finally:
        user32.SetThreadDpiAwarenessContext(before)
    return info.screen.left, info.screen.top, info.screen.right, info.screen.bottom
