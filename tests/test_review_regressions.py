from fastapi.testclient import TestClient

from backend.analysis.conditions_engine import ConditionsEngine
from backend.analysis.rival_tracker import RivalTracker
from backend.analysis.strategy_engine import StrategyEngine
from backend.api.server import create_app
from backend.config import AppConfig, TelemetryConfig, VoiceConfig
from backend.telemetry.models import (
    RadioEvent,
    RadioPriority,
    RawConditionsData,
    RawDriverEntry,
    StrategyMode,
    TelemetryFrame,
    VisionConfig,
)
from backend.telemetry.r3e_struct import R3EShared, shared_to_telemetry_frame
from backend.telemetry.session_store import SessionStore
from backend.vision.service import VisionCoachingService
from backend.vision.vlm_client import VisionClient, VisionModelCheck, VisionModelOutput
from tests.test_vision_guard_and_capture import _FakeCapture, _FakeWindowGuard


def test_fuel_sentinel_disabled_does_not_trigger_box():
    shared = R3EShared()
    shared.layout_length = 4000.0
    shared.fuel_left = -1.0
    shared.fuel_capacity = -1.0
    shared.fuel_per_lap = -1.0
    shared.fuel_use_active = 0
    frame = shared_to_telemetry_frame(shared, timestamp=10.0)
    assert frame.fuel_available is False

    strat = StrategyEngine()
    state, alerts = strat.update(frame)
    assert state.mode != StrategyMode.BOX
    assert not any(a.key == "box_fuel_critical" for a in alerts)


def test_rival_tracker_pit_spike_qualify_and_sf_flicker():
    tracker = RivalTracker()
    # Qualify session: best-lap delta must NOT trigger hunting/under_pressure alerts
    q_frame = TelemetryFrame(timestamp=10.0, session_type=1, player_slot_id=1, position=2, num_cars=2, lap_number=3)
    q_rivals = [
        RawDriverEntry(slot_id=2, driver_name="P1 Quali", place=1, place_class=1, lap_distance=500.0, sector_time_best_self=[25.0, 52.0, 79.5]),
        RawDriverEntry(slot_id=1, driver_name="Player", place=2, place_class=2, lap_distance=0.0, sector_time_best_self=[25.1, 52.2, 80.0]),
    ]
    q_sum, _ = tracker.update(q_frame, q_rivals)
    assert q_sum.battle_status == "clear"

    # Race session: pit-stop spike must clear closing_rate history, and S/F line crossing must not flicker lapped_relation
    tracker.reset()
    r1 = RawDriverEntry(slot_id=2, driver_name="Ahead", place=1, place_class=1, completed_laps=3, lap_distance_fraction=0.01, time_delta_behind=1.0)
    p1 = RawDriverEntry(slot_id=1, driver_name="Player", place=2, place_class=2, completed_laps=2, lap_distance_fraction=0.99, time_delta_front=1.0)
    f_sf = TelemetryFrame(timestamp=20.0, session_type=2, player_slot_id=1, position=2, num_cars=2, completed_laps=2, lap_number=3, lap_distance_fraction=0.99)
    sum_sf, _ = tracker.update(f_sf, [r1, p1])
    assert sum_sf.standings[0].lapped_relation == "same_lap"

    # Rival enters pitlane on lap 4 -> clears history so pit-out doesn't create -12s/lap spike
    r1_pit = r1.model_copy(update={"in_pitlane": 1, "num_pitstops": 1})
    tracker.update(f_sf.model_copy(update={"lap_number": 4}), [r1_pit, p1])
    r1_out = r1.model_copy(update={"in_pitlane": 0, "num_pitstops": 1})
    p1_out = p1.model_copy(update={"time_delta_front": 24.0})
    sum_out, _ = tracker.update(f_sf.model_copy(update={"lap_number": 5}), [r1_out, p1_out])
    assert sum_out.car_ahead is not None
    assert sum_out.car_ahead.closing_rate_s_per_lap is None


def test_conditions_gradual_damage_and_time_plus_lap():
    engine = ConditionsEngine()
    frame = TelemetryFrame(timestamp=10.0, lap_time_best=100.0)
    all_alerts = []
    for dmg in (0.98, 0.95, 0.91, 0.88):  # 2%, 5%, 9%, 12%
        rc = RawConditionsData(damage_aerodynamics=dmg, session_length_format=2, session_time_remaining=500.0)
        cond, alerts = engine.update(frame, rc, avg_lap_time_s=100.0)
        all_alerts.extend(alerts)
        assert cond.estimated_laps_remaining == 6.0  # 500/100 + 1 extra lap
    assert any(a.key == "car_damage" for a in all_alerts)


class _MalformedVisionClient(VisionClient):
    async def check_model(self, model: str) -> VisionModelCheck:
        return VisionModelCheck(ollama_online=True, model_found=True, supports_vision=True)

    async def list_vision_models(self) -> list[str]:
        return ["qwen2.5vl:7b"]

    async def analyze_frame(self, jpeg_bytes, telemetry_prompt_context, model, config, question=None) -> VisionModelOutput:
        return VisionModelOutput(
            ok=True,
            data={
                "driving_score": None,
                "confidence": None,
                "driving_line_rating": "bogus_enum",
                "coaching_tip": "Hit the apex.",
            },
        )


async def test_vision_service_handles_malformed_vlm_json_gracefully():
    svc = VisionCoachingService(
        VisionConfig(enabled=True),
        _FakeWindowGuard(allowed=True),
        _FakeCapture(ok=True),
        _MalformedVisionClient(),
    )
    res = await svc.analyze_now(TelemetryFrame(timestamp=1.0, car_speed_kph=120.0), trigger="manual")
    assert res.ok is True
    assert res.evaluation is not None
    assert res.evaluation.driving_line_rating == "unknown"
    assert res.evaluation.confidence == 0.7


def test_session_store_category_and_vision_patch_validation(tmp_path):
    store = SessionStore(tmp_path / "data")
    store.create_session("s1", 1.0, "Spa", "GP", "GT3", 2, 4000.0)
    store.save_radio_event(
        "s1",
        RadioEvent(
            id="r1",
            timestamp=2.0,
            speaker="engineer",
            priority=RadioPriority.TACTICAL,
            category="rival",
            text="P2 pitting",
            lap_number=1,
        ),
    )
    hist = store.get_radio_history("s1")
    assert len(hist) == 1
    assert hist[0].category == "rival"

    cfg = AppConfig(telemetry=TelemetryConfig(source="replay", data_dir=str(tmp_path / "data2")), voice=VoiceConfig(enabled=False))
    app = create_app(cfg, window_guard=_FakeWindowGuard(), capture_backend=_FakeCapture(), vision_client=_MalformedVisionClient())
    with TestClient(app) as client:
        bad = client.patch("/api/vision/config", json={"passive_interval_s": 1.0})
        assert bad.status_code == 422
