import asyncio
import pytest

from backend.telemetry.models import TelemetryFrame, VisionConfig
from backend.vision.service import VisionCoachingService
from backend.vision.vlm_client import VisionClient, VisionModelCheck, VisionModelOutput
from tests.test_vision_guard_and_capture import _FakeCapture, _FakeWindowGuard


class _FakeVisionClient(VisionClient):
    def __init__(self, supports_vision: bool = True):
        self.supports_vision = supports_vision
        self.calls = 0

    async def check_model(self, model: str) -> VisionModelCheck:
        return VisionModelCheck(
            ollama_online=True,
            model_found=True,
            supports_vision=self.supports_vision,
            available_vision_models=["qwen2.5vl:7b"] if self.supports_vision else [],
        )

    async def list_vision_models(self) -> list[str]:
        return ["qwen2.5vl:7b"] if self.supports_vision else []

    async def analyze_frame(self, jpeg_bytes, telemetry_prompt_context, model, config, question=None) -> VisionModelOutput:
        self.calls += 1
        return VisionModelOutput(
            ok=True,
            data={
                "driving_score": 84,
                "driving_line_rating": "late_apex",
                "apex_verdict": "late",
                "entry_line": "Turned in 3m late",
                "apex_note": "Missed inside curb by 0.5m",
                "exit_usage": "Used 80% of exit track",
                "curb_usage": "Light touch on exit curb",
                "track_limits_status": "clean",
                "track_limits_note": "All 4 wheels inside white line",
                "traffic_assessment": "Clear ahead",
                "consistency_note": "Smooth steering trace",
                "coaching_tip": "Turn in 3 meters earlier to clip the inside apex curb.",
                "visual_lighting": "overcast",
                "visual_visibility": "clear",
                "observed_conditions": "Dry tarmac under overcast sky",
                "confidence": 0.88,
            },
        )


@pytest.mark.asyncio
async def test_vision_service_active_passive_and_privacy_gating():
    guard = _FakeWindowGuard(allowed=False, state="paused_not_raceroom")
    cap = _FakeCapture(ok=True)
    vlm = _FakeVisionClient()
    svc = VisionCoachingService(VisionConfig(enabled=True, passive_enabled=True, passive_interval_s=5.0), guard, cap, vlm)

    frame = TelemetryFrame(timestamp=10.0, car_speed_kph=145.0, lap_number=2, lap_distance=540.0)

    # 1. Non-RaceRoom foreground -> fail-closed, VLM never called, no title leak
    res_blocked = await svc.analyze_now(frame, trigger="manual")
    assert res_blocked.ok is False
    assert vlm.calls == 0
    assert res_blocked.status.guard_state == "paused_not_raceroom"
    assert "chrome" not in (res_blocked.skipped_reason or "").lower()

    # 2. Switch foreground to RaceRoom, but car in menus -> passive skipped
    guard.allowed = True
    guard.state = "active_raceroom"
    menu_frame = frame.model_copy(update={"in_menus": True})
    ev_menu = await svc.run_passive_step(menu_frame)
    assert ev_menu is None
    assert vlm.calls == 0

    # 3. On-track driving -> passive succeeds, records evaluation & audit log
    # Reset cooldown for deterministic test
    svc._last_passive_attempt_at = 0.0
    ev = await svc.run_passive_step(frame)
    assert ev is not None
    assert ev.driving_score == 84
    assert ev.driving_line_rating == "late_apex"
    assert ev.visual_lighting == "overcast"
    assert ev.verified_process == "RRRE64.exe"
    assert vlm.calls == 1
    assert len(svc.get_history()) == 1

    # 4. Refresh model status
    st = await svc.refresh_model_status()
    assert st.ollama_vision_ready is True
    assert "qwen2.5vl:7b" in st.available_vision_models

    # 5. Disable kill switch immediately blocks
    st_off = svc.update_config({"enabled": False})
    assert st_off.guard_state == "disabled"
    assert st_off.capture_allowed is False
