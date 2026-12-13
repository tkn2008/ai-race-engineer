from backend.telemetry.models import VisionConfig, VisionGuardResult
from backend.vision.capture import CaptureBackend, CaptureOutcome, Win32PrintWindowCapture
from backend.vision.window_guard import Win32RaceRoomWindowGuard, WindowGuard


def test_win32_window_guard_fails_closed_on_non_windows_and_disabled():
    guard = Win32RaceRoomWindowGuard()

    res_disabled = guard.check(VisionConfig(enabled=False))
    assert res_disabled.allowed is False
    assert res_disabled.state == "disabled"

    # On Linux CI, must fail closed with unsupported_platform (never desktop fallback)
    res_enabled = guard.check(VisionConfig(enabled=True))
    assert res_enabled.allowed is False
    assert res_enabled.state == "unsupported_platform"
    assert guard.is_hwnd_still_foreground(12345) is False


def test_capture_fails_closed_on_invalid_guard_or_non_windows():
    cap = Win32PrintWindowCapture()
    guard = Win32RaceRoomWindowGuard()
    cfg = VisionConfig(enabled=True)

    bad_guard = VisionGuardResult(
        allowed=False,
        state="paused_not_raceroom",
        reason="Foreground window is not RaceRoom; capture paused",
    )
    out = cap.capture_window(bad_guard, cfg, guard)
    assert out.ok is False
    assert out.jpeg_bytes is None
    assert "not RaceRoom" in out.reason


class _FakeWindowGuard(WindowGuard):
    def __init__(self, allowed: bool = True, state: str = "active_raceroom", proc: str | None = "RRRE64.exe"):
        self.allowed = allowed
        self.state = state
        self.proc = proc
        self.still_fg = True

    def check(self, config: VisionConfig) -> VisionGuardResult:
        if not config.enabled:
            return VisionGuardResult(allowed=False, state="disabled", reason="Vision disabled")
        return VisionGuardResult(
            allowed=self.allowed,
            state=self.state,  # type: ignore[arg-type]
            reason="Foreground window is not RaceRoom; capture paused" if not self.allowed else "Verified RRRE64.exe",
            hwnd=999 if self.allowed else None,
            pid=4242 if self.allowed else None,
            verified_process=self.proc if self.allowed else None,
            client_width=1920,
            client_height=1080,
        )

    def is_hwnd_still_foreground(self, hwnd: int) -> bool:
        return self.still_fg


class _FakeCapture(CaptureBackend):
    def __init__(self, ok: bool = True):
        self.ok = ok

    def capture_window(self, guard_result, config, window_guard, game_using_vr=False) -> CaptureOutcome:
        if not guard_result.allowed:
            return CaptureOutcome(ok=False, error_state=guard_result.state, reason=guard_result.reason)
        if not self.ok:
            return CaptureOutcome(ok=False, error_state="focus_lost_mid_capture", reason="Lost focus")
        return CaptureOutcome(ok=True, jpeg_bytes=b"\xff\xd8\xff\xe0FAKEJPEG", width=1024, height=576, reason="ok")
