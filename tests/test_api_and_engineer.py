from fastapi.testclient import TestClient

from backend.ai.engineer import EngineerOrchestrator
from backend.analysis.strategy_engine import StrategyAlert
from backend.api.server import create_app
from backend.config import AIConfig, AppConfig, TelemetryConfig, VoiceConfig
from backend.telemetry.models import RadioPriority, TelemetryFrame, VisionConfig
from backend.telemetry.sources import SyntheticRaceRoomSimulator
from tests.test_vision_guard_and_capture import _FakeCapture, _FakeWindowGuard
from tests.test_vision_service import _FakeVisionClient


def test_critical_alert_bypasses_straightaway_queue():
    orch = EngineerOrchestrator(AIConfig(), speak_on_straights_only=True)
    orch.enqueue_alerts(
        [
            StrategyAlert(key="coach_tip", priority=RadioPriority.COACHING, message="Brake later T1"),
            StrategyAlert(key="box_now", priority=RadioPriority.CRITICAL, message="Box this lap for fuel!"),
        ],
        [],
        now=100.0,
    )
    # Mid-corner (high lat_g, braking) -> CRITICAL must still pop immediately!
    mid_corner = TelemetryFrame(timestamp=100.5, lat_g=1.6, brake=0.8, car_speed_kph=110.0)
    ev = orch.pop_ready_callout(mid_corner)
    assert ev is not None
    assert ev.priority == RadioPriority.CRITICAL
    assert "Box this lap" in ev.text

    # Remaining COACHING alert waits until straightaway
    assert orch.pop_ready_callout(mid_corner) is None
    straight = TelemetryFrame(timestamp=102.0, lat_g=0.05, brake=0.0, car_speed_kph=210.0)
    ev2 = orch.pop_ready_callout(straight)
    assert ev2 is not None
    assert ev2.priority == RadioPriority.COACHING


def test_end_to_end_replay_api_rivals_conditions_vision_and_websocket(tmp_path):
    cfg = AppConfig(
        telemetry=TelemetryConfig(source="replay", data_dir=str(tmp_path / "data"), poll_hz=60, stream_hz=15),
        voice=VoiceConfig(enabled=False),
        vision=VisionConfig(enabled=True, passive_enabled=False),
    )
    sim = SyntheticRaceRoomSimulator(dt=1.0 / 60.0, real_time=False)
    guard = _FakeWindowGuard(allowed=True, state="active_raceroom")
    cap = _FakeCapture(ok=True)
    vlm = _FakeVisionClient()
    app = create_app(cfg, source=sim, window_guard=guard, capture_backend=cap, vision_client=vlm)
    runtime = app.state.runtime

    while (runtime.latest_frame is None) or (runtime.latest_frame.completed_laps < 2):
        bundle = sim.read_bundle()
        runtime.process_bundle(bundle)

    assert runtime.session_id is not None
    assert len(runtime.completed_laps) == 2

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["ok"] is True
        assert health.json()["vision"]["guard_state"] == "active_raceroom"

        rivals = client.get("/api/rivals")
        assert rivals.status_code == 200
        assert rivals.json()["total_cars"] == 6
        assert rivals.json()["car_ahead"]["driver_name"] == "M. Engel"

        cond = client.get("/api/conditions")
        assert cond.status_code == 200
        assert cond.json()["weather"]["telemetry_weather_available"] is False
        assert cond.json()["weather"]["provenance"] == "telemetry_only"

        # Active RaceRoom-only vision analyze
        vis_res = client.post("/api/vision/analyze", json={"question": "How is my apex?", "trigger": "manual"})
        assert vis_res.status_code == 200
        assert vis_res.json()["ok"] is True
        assert vis_res.json()["evaluation"]["driving_score"] == 84

        # Conditions should now include vision lighting cue with honest provenance
        cond2 = client.get("/api/conditions").json()
        assert cond2["weather"]["telemetry_weather_available"] is False
        assert cond2["weather"]["provenance"] == "telemetry_plus_vision"
        assert cond2["weather"]["vision_lighting"] == "overcast"

        # Radio ask with vision intent triggers active vision + returns line score
        radio_vis = client.post("/api/radio/ask", json={"question": "How was my racing line and apex?"})
        assert radio_vis.status_code == 200
        assert "84" in radio_vis.json()["text"] or "apex" in radio_vis.json()["text"].lower()

        # Radio ask for rivals & weather
        radio_rival = client.post("/api/radio/ask", json={"question": "Who is the rival ahead of me?"})
        assert radio_rival.status_code == 200
        assert "M. Engel" in radio_rival.json()["text"]

        sessions = client.get("/api/sessions").json()
        sid = sessions[0]["session_id"]

        trace = client.get(f"/api/sessions/{sid}/laps/2/trace").json()
        assert len(trace["samples"]) > 100

        chat = client.post(
            "/api/chat",
            json={
                "session_id": sid,
                "messages": [{"role": "user", "content": "Where am I losing time?"}],
            },
        )
        assert chat.status_code == 200
        assert len(chat.json()["reply"]) > 10

        with client.websocket_connect("/ws/live") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "telemetry"
            assert msg["session_id"] == sid
            assert msg["rivals"]["total_cars"] == 6
            assert msg["conditions"]["weather"]["telemetry_weather_available"] is False
