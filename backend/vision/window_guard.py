from __future__ import annotations

import ctypes
import os
import sys
from abc import ABC, abstractmethod

from backend.telemetry.models import VisionConfig, VisionGuardResult


class WindowGuard(ABC):
    @abstractmethod
    def check(self, config: VisionConfig) -> VisionGuardResult:
        """Verify whether RaceRoom is the active, visible, allowlisted target window."""

    @abstractmethod
    def is_hwnd_still_foreground(self, hwnd: int) -> bool:
        """Post-capture TOCTOU check confirming the captured HWND is still foreground."""


class Win32RaceRoomWindowGuard(WindowGuard):
    """
    Fail-closed Win32 WindowGuard with explicit 64-bit ctypes argtypes/restype.
    Only permits capture of allowlisted RaceRoom executables (RRRE64.exe / RRRE.exe).
    Never logs or returns non-RaceRoom window titles or process names.
    """

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    DWMWA_CLOAKED = 14

    def __init__(self) -> None:
        self._dpi_initialized = False
        self._win32_ready = False
        if sys.platform == "win32":
            self._init_win32()

    def _init_win32(self) -> None:
        from ctypes import wintypes

        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        try:
            self._dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
            self._dwmapi.DwmGetWindowAttribute.argtypes = [
                wintypes.HWND,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            self._dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
        except Exception:
            self._dwmapi = None

        self._user32.GetForegroundWindow.argtypes = []
        self._user32.GetForegroundWindow.restype = wintypes.HWND

        self._user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self._user32.GetWindowThreadProcessId.restype = wintypes.DWORD

        self._user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self._user32.IsWindowVisible.restype = wintypes.BOOL

        self._user32.IsIconic.argtypes = [wintypes.HWND]
        self._user32.IsIconic.restype = wintypes.BOOL

        self._user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        self._user32.GetClientRect.restype = wintypes.BOOL

        self._kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self._kernel32.OpenProcess.restype = wintypes.HANDLE

        self._kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        self._kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel32.CloseHandle.restype = wintypes.BOOL

        try:
            self._user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            self._user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
            self._user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass
        self._dpi_initialized = True
        self._win32_ready = True

    def _get_process_basename(self, pid: int) -> str | None:
        if sys.platform != "win32" or pid <= 0 or not self._win32_ready:
            return None
        from ctypes import wintypes

        handle = self._kernel32.OpenProcess(self.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            buf_len = wintypes.DWORD(1024)
            buf = ctypes.create_unicode_buffer(1024)
            ok = self._kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len))
            if not ok:
                return None
            return os.path.basename(buf.value)
        finally:
            self._kernel32.CloseHandle(handle)

    def _find_raceroom_hwnd(self, allowed: set[str]) -> tuple[int, int, str] | None:
        if sys.platform != "win32" or not self._win32_ready:
            return None
        from ctypes import wintypes

        found: list[tuple[int, int, str]] = []
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            if not self._user32.IsWindowVisible(hwnd) or self._user32.IsIconic(hwnd):
                return True
            rect = wintypes.RECT()
            if not self._user32.GetClientRect(hwnd, ctypes.byref(rect)):
                return True
            if (rect.right - rect.left) < 320 or (rect.bottom - rect.top) < 240:
                return True
            pid = wintypes.DWORD(0)
            self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            proc = self._get_process_basename(int(pid.value))
            if proc and proc.lower() in allowed:
                found.append((int(hwnd), int(pid.value), proc))
                return False
            return True

        self._user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
        return found[0] if found else None

    def is_hwnd_still_foreground(self, hwnd: int) -> bool:
        if sys.platform != "win32" or not hwnd or not self._win32_ready:
            return False
        return int(self._user32.GetForegroundWindow() or 0) == int(hwnd)

    def check(self, config: VisionConfig) -> VisionGuardResult:
        if not config.enabled:
            return VisionGuardResult(allowed=False, state="disabled", reason="Vision capture is disabled")

        if sys.platform != "win32" or not self._win32_ready:
            return VisionGuardResult(
                allowed=False,
                state="unsupported_platform",
                reason="RaceRoom window capture requires Windows Win32",
            )

        from ctypes import wintypes

        allowed_procs = {p.lower() for p in config.allowed_processes}

        hwnd: int = 0
        pid_val: int = 0
        proc_name: str | None = None

        if config.require_foreground:
            hwnd = int(self._user32.GetForegroundWindow() or 0)
            if not hwnd:
                return VisionGuardResult(
                    allowed=False,
                    state="paused_not_raceroom",
                    reason="No foreground window active",
                )
            pid = wintypes.DWORD(0)
            self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pid_val = int(pid.value)
            proc_name = self._get_process_basename(pid_val)
            if proc_name is None:
                return VisionGuardResult(
                    allowed=False,
                    state="process_query_failed",
                    reason="Could not verify foreground process identity",
                )
            if proc_name.lower() not in allowed_procs:
                return VisionGuardResult(
                    allowed=False,
                    state="paused_not_raceroom",
                    reason="Foreground window is not RaceRoom; capture paused",
                )
        else:
            match = self._find_raceroom_hwnd(allowed_procs)
            if not match:
                return VisionGuardResult(
                    allowed=False,
                    state="raceroom_not_running",
                    reason="RaceRoom window not found",
                )
            hwnd, pid_val, proc_name = match

        if not self._user32.IsWindowVisible(hwnd):
            return VisionGuardResult(
                allowed=False,
                state="raceroom_not_running",
                reason="RaceRoom window is not visible",
            )

        if self._user32.IsIconic(hwnd):
            return VisionGuardResult(
                allowed=False,
                state="raceroom_minimized",
                reason="RaceRoom window is minimized",
                hwnd=hwnd,
                pid=pid_val,
                verified_process=proc_name,
            )

        if self._dwmapi is not None:
            cloaked = ctypes.c_int(0)
            hr = self._dwmapi.DwmGetWindowAttribute(hwnd, self.DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
            if hr == 0 and cloaked.value != 0:
                return VisionGuardResult(
                    allowed=False,
                    state="raceroom_cloaked",
                    reason="RaceRoom window is cloaked on another desktop",
                    hwnd=hwnd,
                    pid=pid_val,
                    verified_process=proc_name,
                )

        rect = wintypes.RECT()
        if not self._user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return VisionGuardResult(
                allowed=False,
                state="window_too_small",
                reason="Unable to read RaceRoom client area dimensions",
                hwnd=hwnd,
                pid=pid_val,
                verified_process=proc_name,
            )
        width = int(rect.right - rect.left)
        height = int(rect.bottom - rect.top)
        if width < 320 or height < 240:
            return VisionGuardResult(
                allowed=False,
                state="window_too_small",
                reason=f"RaceRoom client area too small ({width}x{height})",
                hwnd=hwnd,
                pid=pid_val,
                verified_process=proc_name,
                client_width=width,
                client_height=height,
            )

        return VisionGuardResult(
            allowed=True,
            state="active_raceroom",
            reason=f"Verified {proc_name} ({width}x{height})",
            hwnd=hwnd,
            pid=pid_val,
            verified_process=proc_name,
            client_width=width,
            client_height=height,
        )
