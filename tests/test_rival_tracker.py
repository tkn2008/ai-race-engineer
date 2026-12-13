from backend.analysis.rival_tracker import (
    RivalTracker,
    decode_cumulative_sectors,
    wrapped_relative_distance,
)
from backend.telemetry.models import RawDriverEntry, TelemetryFrame


def _frame(**overrides) -> TelemetryFrame:
    base = TelemetryFrame(
        timestamp=100.0,
        session_type=2,
        player_slot_id=10,
        player_class_id=1,
        position=2,
        position_class=2,
        num_cars=3,
        track_length=4000.0,
        lap_distance=1000.0,
        completed_laps=3,
        lap_number=4,
        car_speed_mps=50.0,
    )
    return base.model_copy(update=overrides)


def test_cumulative_sectors_and_wrapped_distance():
    secs, lap = decode_cumulative_sectors([28.5, 61.0, 92.2])
    assert secs[0] == 28.5
    assert abs(secs[1] - 32.5) < 1e-6
    assert abs(secs[2] - 31.2) < 1e-6
    assert lap == 92.2

    secs_na, lap_na = decode_cumulative_sectors([-1.0, -1.0, -1.0])
    assert secs_na == [None, None, None]
    assert lap_na is None

    # Wrapped track distance across start/finish line
    assert wrapped_relative_distance(100.0, 3900.0, 4000.0) == 200.0
    assert wrapped_relative_distance(3900.0, 100.0, 4000.0) == -200.0


def test_rival_tracker_gaps_closing_rate_and_alerts():
    tracker = RivalTracker()
    rivals = [
        RawDriverEntry(
            slot_id=5,
            driver_name="Alice Leader",
            class_id=1,
            place=1,
            place_class=1,
            lap_distance=1080.0,
            completed_laps=3,
            time_delta_behind=1.6,
            sector_time_previous_self=[28.0, 60.0, 91.5],
            tire_subtype_front=2,
            tire_subtype_rear=2,
        ),
        RawDriverEntry(
            slot_id=10,
            driver_name="Player",
            class_id=1,
            place=2,
            place_class=2,
            lap_distance=1000.0,
            completed_laps=3,
            time_delta_front=1.6,
            time_delta_behind=0.9,
            sector_time_previous_self=[27.8, 59.8, 91.0],
        ),
        RawDriverEntry(
            slot_id=15,
            driver_name="Bob GT4",
            class_id=2,
            place=3,
            place_class=1,
            lap_distance=950.0,
            completed_laps=3,
            time_delta_front=0.9,
            penalty_type=0,
        ),
    ]

    summary, alerts = tracker.update(_frame(lap_number=4), rivals)
    assert summary.total_cars == 3
    assert summary.car_ahead is not None and summary.car_ahead.slot_id == 5
    assert summary.car_ahead.gap_to_player_s == -1.6  # negative = AHEAD
    assert summary.car_behind is not None and summary.car_behind.slot_id == 15
    assert summary.car_behind.gap_to_player_s == 0.9   # positive = BEHIND
    assert summary.car_behind.same_class is False
    assert summary.car_behind.has_penalty is True
    assert summary.car_ahead.tire_compound_front == "Soft"
    assert any(a.key == "rival_pen_15" for a in alerts)

    # Next lap: gap to Alice shrinks from 1.6s to 1.0s -> positive closing_rate = +0.6 s/lap
    rivals[1] = rivals[1].model_copy(update={"time_delta_front": 1.0})
    summary2, alerts2 = tracker.update(_frame(lap_number=5), rivals)
    assert summary2.car_ahead is not None
    assert summary2.car_ahead.closing_rate_s_per_lap is not None
    assert abs(summary2.car_ahead.closing_rate_s_per_lap - 0.6) < 1e-6
    assert summary2.car_ahead.gap_trend == "closing"
    assert summary2.battle_status in ("hunting", "under_pressure")
