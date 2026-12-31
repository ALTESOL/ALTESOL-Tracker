"""Windows-only API: foreground executable, time since input, autostart, mutex.

No keyboard events, screenshots, file names, or window titles are recorded.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
from tracker_core import Probe

ON_WINDOWS = sys.platform == "win32"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "ALTESOL Tracker"


class LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


class WindowsProbe:
    def __init__(self):
        if not ON_WINDOWS:
            raise OSError("ALTESOL Tracker supports Windows; use --demo for a preview.")
        self.u = ctypes.WinDLL("user32", use_last_error=True)
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.u.GetForegroundWindow.restype = wintypes.HWND
        self.u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.u.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.u.GetLastInputInfo.argtypes = [ctypes.POINTER(LastInputInfo)]
        self.u.GetLastInputInfo.restype = wintypes.BOOL
        self.k.GetTickCount.restype = wintypes.DWORD
        self.k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.k.OpenProcess.restype = wintypes.HANDLE
        self.k.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self.k.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self.k.CloseHandle.argtypes = [wintypes.HANDLE]
        self.k.CloseHandle.restype = wintypes.BOOL

    def poll(self) -> Probe:
        li = LastInputInfo(ctypes.sizeof(LastInputInfo), 0)
        if not self.u.GetLastInputInfo(ctypes.byref(li)):
            return Probe(False, 0, False)
        idle_ms = (self.k.GetTickCount() - li.dwTime) & 0xFFFFFFFF
        hwnd = self.u.GetForegroundWindow()
        if not hwnd:
            return Probe(False, idle_ms / 1000)
        pid = wintypes.DWORD()
        self.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return Probe(False, idle_ms / 1000)
        h = self.k.OpenProcess(0x1000, False, pid.value)  # QUERY_LIMITED_INFORMATION
        if not h:
            return Probe(False, idle_ms / 1000)
        try:
            buf = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buf))
            ok = self.k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
            name = Path(buf.value).name.casefold() if ok else ""
            return Probe(name in {"code.exe", "code - insiders.exe"}, idle_ms / 1000)
        finally:
            self.k.CloseHandle(h)


class InstanceLock:
    def __init__(self):
        self.handle = None
        if not ON_WINDOWS:
            return
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.k.CreateMutexW.restype = wintypes.HANDLE
        self.k.CloseHandle.argtypes = [wintypes.HANDLE]
        self.k.CloseHandle.restype = wintypes.BOOL
        ctypes.set_last_error(0)
        self.handle = self.k.CreateMutexW(None, False, r"Local\ALTESOL.Tracker.v1")
        error = ctypes.get_last_error()
        if not self.handle:
            raise OSError(error, "Unable to create instance lock.")
        if error == 183:
            self.close()
            raise RuntimeError("ALTESOL Tracker уже запущен — посмотри в системный трей.")

    def close(self):
        if self.handle:
            self.k.CloseHandle(self.handle)
            self.handle = None


def startup_enabled() -> bool:
    if not ON_WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_NAME)
        return True
    except FileNotFoundError:
        return False


def set_startup(enabled: bool, script: Path | None = None) -> None:
    if not ON_WINDOWS:
        return
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            exe = Path(sys.executable)
            pythonw = exe.with_name("pythonw.exe")
            if pythonw.exists():
                exe = pythonw
            script = (script or Path(__file__).with_name("main.py")).resolve()
            command = subprocess.list2cmdline([str(exe), str(script)])
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass


def data_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "ALTESOL" / "Tracker"
