from backend.analysis.strategy_engine import StrategyEngine
from backend.telemetry.models import StrategyMode, TelemetryFrame, WheelArray


def _make_frame(**overrides) -> TelemetryFrame:
    base = TelemetryFrame(
        timestamp=1000.0,
        fuel_left=20.0,
        fuel_per_lap=2.5,
        position=4,
        num_cars=20,
        time_delta_front=1.4,
        time_delta_behind=4.0,
        tire_temp_center=WheelArray(fl=85, fr=85, rl=86, rr=86),
        tire_temp_optimal=WheelArray(fl=85, fr=85, rl=85, rr=85),
        tire_temp_hot=WheelArray(fl=105, fr=105, rl=105, rr=105),
        tire_temp_cold=WheelArray(fl=60, fr=60, rl=60, rr=60),
        tire_wear=WheelArray(fl=0.85, fr=0.85, rl=0.82, rr=0.82),
    )
    return base.model_copy(update=overrides)


def test_strategy_push_conserve_and_box_transitions():
    engine = StrategyEngine()

    # 1. Closing on car ahead with optimal tires & ample fuel -> PUSH
    state, alerts = engine.update(_make_frame(lap_number=1, time_delta_front=1.5))
    assert state.mode == StrategyMode.PUSH
    assert any(a.key == "push_closing_front" for a in alerts)

    # 2. Rear tires overheating near hot_temp -> CONSERVE
    state, alerts = engine.update(
        _make_frame(
            lap_number=2,
            tire_temp_center=WheelArray(fl=88, fr=88, rl=103, rr=102),
        )
    )
    assert state.mode == StrategyMode.CONSERVE
    assert state.tire_temp_status["rl"] == "hot"
    assert any(a.key == "conserve_tire_hot" for a in alerts)

    # 3. Critical fuel (< 1.35 laps left) -> BOX
    state, alerts = engine.update(_make_frame(lap_number=3, fuel_left=2.8, fuel_per_lap=2.5))
    assert state.mode == StrategyMode.BOX
    assert any(a.key == "box_fuel_critical" for a in alerts)

    # 4. Critical tire wear (< 22%) -> BOX
    state, alerts = engine.update(
        _make_frame(
            lap_number=4,
            fuel_left=20.0,
            tire_wear=WheelArray(fl=0.55, fr=0.55, rl=0.19, rr=0.25),
        )
    )
    assert state.mode == StrategyMode.BOX
    assert any(a.key == "box_tire_wear" for a in alerts)
