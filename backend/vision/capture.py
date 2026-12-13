from __future__ import annotations

import ctypes
import io
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass

from backend.telemetry.models import VisionConfig, VisionGuardResult, VisionGuardState
from backend.vision.window_guard import WindowGuard


@dataclass
class CaptureOutcome:
    ok: bool
    jpeg_bytes: bytes | None = None
    error_state: VisionGuardState | None = None
    reason: str = ""
    width: int = 0
    height: int = 0


class CaptureBackend(ABC):
    @abstractmethod
    def capture_window(
        self,
        guard_result: VisionGuardResult,
        config: VisionConfig,
        window_guard: WindowGuard,
        game_using_vr: bool = False,
    ) -> CaptureOutcome:
        """Capture ONLY the verified RaceRoom HWND client area into RAM-only JPEG bytes."""


def encode_rgb_to_jpeg(
    raw_bgra: bytes,
    width: int,
    height: int,
    max_width: int = 1024,
    jpeg_quality: int = 80,
) -> tuple[bytes, int, int, float, float]:
    """Convert BGRA buffer to resized RAM-only JPEG bytes and return (bytes, w, h, mean_luma, std_luma)."""
    from PIL import Image, ImageStat

    img = Image.frombuffer("RGBA", (width, height), raw_bgra, "raw", "BGRA", 0, 1).convert("RGB")
    stat = ImageStat.Stat(img.convert("L"))
    mean_luma = float(stat.mean[0]) if stat.mean else 0.0
    std_luma = float(stat.stddev[0]) if stat.stddev else 0.0

    out_w, out_h = width, height
    if max_width > 0 and width > max_width:
        scale = max_width / float(width)
        out_w = max_width
        out_h = max(1, int(round(height * scale)))
        img = img.resize((out_w, out_h), Image.Resampling.BILINEAR)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=max(30, min(95, jpeg_quality)))
    return buf.getvalue(), out_w, out_h, mean_luma, std_luma


class Win32PrintWindowCapture(CaptureBackend):
    """
    Window-isolated Win32 PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT) capture
    with explicit 64-bit ctypes argtypes/restype. Zero desktop/full-screen fallback.
    """

    PW_CLIENTONLY = 0x1
    PW_RENDERFULLCONTENT = 0x2
    BI_RGB = 0
    DIB_RGB_COLORS = 0

    def __init__(self) -> None:
        self._win32_ready = False
        if sys.platform == "win32":
            self._init_win32()

    def _init_win32(self) -> None:
        from ctypes import wintypes

        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

        self._user32.GetDC.argtypes = [wintypes.HWND]
        self._user32.GetDC.restype = wintypes.HDC

        self._user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
        self._user32.ReleaseDC.restype = ctypes.c_int

        self._user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
        self._user32.PrintWindow.restype = wintypes.BOOL

        self._gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
        self._gdi32.CreateCompatibleDC.restype = wintypes.HDC

        self._gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
        self._gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP

        self._gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        self._gdi32.SelectObject.restype = wintypes.HGDIOBJ

        self._gdi32.GetDIBits.argtypes = [
            wintypes.HDC,
            wintypes.HBITMAP,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.UINT,
        ]
        self._gdi32.GetDIBits.restype = ctypes.c_int

        self._gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        self._gdi32.DeleteObject.restype = wintypes.BOOL

        self._gdi32.DeleteDC.argtypes = [wintypes.HDC]
        self._gdi32.DeleteDC.restype = wintypes.BOOL

        try:
            self._user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            self._user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
            self._user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass
        self._win32_ready = True

    def capture_window(
        self,
        guard_result: VisionGuardResult,
        config: VisionConfig,
        window_guard: WindowGuard,
        game_using_vr: bool = False,
    ) -> CaptureOutcome:
        if not guard_result.allowed or not guard_result.hwnd:
            return CaptureOutcome(ok=False, error_state=guard_result.state, reason=guard_result.reason)
        if sys.platform != "win32" or not self._win32_ready:
            return CaptureOutcome(ok=False, error_state="unsupported_platform", reason="Windows required")

        from ctypes import wintypes

        hwnd = int(guard_result.hwnd)
        w = guard_result.client_width
        h = guard_result.client_height
        if w < 320 or h < 240:
            return CaptureOutcome(ok=False, error_state="window_too_small", reason="Client area too small")

        hwnd_dc = self._user32.GetDC(hwnd)
        if not hwnd_dc:
            return CaptureOutcome(ok=False, error_state="capture_failed", reason="Failed to acquire window DC")

        mem_dc = None
        bmp = None
        old_obj = None
        try:
            mem_dc = self._gdi32.CreateCompatibleDC(hwnd_dc)
            bmp = self._gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
            if not mem_dc or not bmp:
                return CaptureOutcome(ok=False, error_state="capture_failed", reason="Failed to allocate GDI bitmap")
            old_obj = self._gdi32.SelectObject(mem_dc, bmp)

            ok = self._user32.PrintWindow(hwnd, mem_dc, self.PW_CLIENTONLY | self.PW_RENDERFULLCONTENT)
            if not ok:
                return CaptureOutcome(ok=False, error_state="capture_failed", reason="PrintWindow returned false")

            if config.require_foreground and not window_guard.is_hwnd_still_foreground(hwnd):
                return CaptureOutcome(
                    ok=False,
                    error_state="focus_lost_mid_capture",
                    reason="RaceRoom lost foreground focus during capture; frame discarded",
                )

            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [
                    ("biSize", wintypes.DWORD),
                    ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD),
                    ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD),
                ]

            bmi = BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.biWidth = w
            bmi.biHeight = -h
            bmi.biPlanes = 1
            bmi.biBitCount = 32
            bmi.biCompression = self.BI_RGB

            buf = ctypes.create_string_buffer(w * h * 4)
            lines = self._gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), self.DIB_RGB_COLORS)
            if lines != h:
                return CaptureOutcome(ok=False, error_state="capture_failed", reason="GetDIBits failed")

            jpeg_bytes, out_w, out_h, mean_luma, std_luma = encode_rgb_to_jpeg(
                buf.raw, w, h, max_width=config.max_image_width, jpeg_quality=config.jpeg_quality
            )
            if mean_luma < 2.0 and std_luma < 1.5:
                err_state: VisionGuardState = (
                    "capture_vr_monitor_view_off" if game_using_vr else "capture_black_frame_hint_borderless"
                )
                hint = (
                    "Black frame captured (enable VR monitor mirror)"
                    if game_using_vr
                    else "Black frame captured (switch RaceRoom to Borderless Windowed mode)"
                )
                return CaptureOutcome(ok=False, error_state=err_state, reason=hint)

            return CaptureOutcome(ok=True, jpeg_bytes=jpeg_bytes, width=out_w, height=out_h, reason="ok")
        except Exception as exc:
            return CaptureOutcome(ok=False, error_state="capture_failed", reason=f"Capture error: {exc}")
        finally:
            if mem_dc and old_obj:
                self._gdi32.SelectObject(mem_dc, old_obj)
            if bmp:
                self._gdi32.DeleteObject(bmp)
            if mem_dc:
                self._gdi32.DeleteDC(mem_dc)
            self._user32.ReleaseDC(hwnd, hwnd_dc)
