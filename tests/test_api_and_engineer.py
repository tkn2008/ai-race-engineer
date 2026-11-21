from fastapi.testclient import TestClient

from backend.api.server import create_app
from backend.config import AppConfig, TelemetryConfig, VoiceConfig
from backend.telemetry.sources import SyntheticRaceRoomSimulator


def test_end_to_end_replay_api_and_websocket(tmp_path):
    cfg = AppConfig(
        telemetry=TelemetryConfig(source="replay", data_dir=str(tmp_path / "data"), poll_hz=60, stream_hz=15),
        voice=VoiceConfig(enabled=False),
    )
    sim = SyntheticRaceRoomSimulator(dt=1.0 / 60.0, real_time=False)
    app = create_app(cfg, source=sim)
    runtime = app.state.runtime

    # Drive 2.2 simulated laps synchronously through runtime.process_frame
    while (runtime.latest_frame is None) or (runtime.latest_frame.completed_laps < 2):
        frame = sim.read_frame()
        runtime.process_frame(frame)

    assert runtime.session_id is not None
    assert len(runtime.completed_laps) == 2

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["ok"] is True

        sessions = client.get("/api/sessions").json()
        assert len(sessions) == 1
        sid = sessions[0]["session_id"]

        laps = client.get(f"/api/sessions/{sid}/laps").json()
        assert len(laps) >= 2

        trace = client.get(f"/api/sessions/{sid}/laps/2/trace").json()
        assert len(trace["samples"]) > 100
        assert trace["reference_lap_number"] == 1

        radio = client.post("/api/radio/ask", json={"question": "How much fuel do I have left?"})
        assert radio.status_code == 200
        assert "liters" in radio.json()["text"].lower()

        chat = client.post(
            "/api/chat",
            json={
                "session_id": sid,
                "messages": [{"role": "user", "content": "Where am I losing time?"}],
            },
        )
        assert chat.status_code == 200
        assert "T1" in chat.json()["reply"] or "T4" in chat.json()["reply"] or len(chat.json()["reply"]) > 10

        with client.websocket_connect("/ws/live") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "telemetry"
            assert msg["session_id"] == sid
