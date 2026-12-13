from backend.analysis.conditions_engine import ConditionsEngine
from backend.telemetry.models import RawConditionsData, TelemetryFrame


def test_honest_weather_provenance_and_proxies():
    engine = ConditionsEngine()
    frame = TelemetryFrame(timestamp=100.0, car_speed_kph=140.0)
    rc = RawConditionsData(
        session_type=2,
        session_phase=5,
        session_length_format=0,
        session_time_remaining=950.0,
        water_left=14.5,  # Brake cooling tank, NOT weather!
        tire_on_mtrl=[1, 2, 2, 1],  # FR & RL on grass
        damage_aerodynamics=0.82,  # 18% damage
        damage_engine=1.0,
        damage_transmission=-1.0,
        damage_suspension=1.0,
        drs_num_activations_left=2147483647,  # endless
        tire_flatspot=[True, False, False, False],
        flag_yellow=1,
        sector_yellow=[0, 1, 0],
        closest_yellow_distance_into_track=320.0,
        pit_window_status=2,
    )

    cond, alerts = engine.update(frame, rc, avg_lap_time_s=95.0)
    assert cond.weather.telemetry_weather_available is False
    assert cond.weather.air_temp_c is None
    assert cond.weather.rain_intensity is None
    assert cond.weather.provenance == "telemetry_only"
    assert cond.brake_water_left_l == 14.5
    assert cond.off_track_wheels == 2
    assert cond.wheel_surface["fr"] == "grass"
    assert abs((cond.damage_pct["aerodynamics"] or 0.0) - 18.0) < 0.01
    assert cond.damage_pct["engine"] == 0.0
    assert cond.damage_pct["transmission"] is None
    assert cond.drs_unlimited is True
    assert cond.drs_activations_left is None
    assert cond.estimated_laps_remaining == 10.0
    assert cond.flags.yellow is True
    assert cond.flags.sector_yellows == [False, True, False]
    assert cond.pit_window_status == "open"
    assert any(a.key == "flatspot_fl" for a in alerts)
    assert any(a.key == "car_damage" for a in alerts)

    # Apply optional VLM visual conditions
    engine.apply_visual_conditions("low_sun", "glare", "dry tarmac", "Low sun glare into T1", 105.0)
    cond2, _ = engine.update(frame, rc, avg_lap_time_s=95.0)
    assert cond2.weather.telemetry_weather_available is False
    assert cond2.weather.provenance == "telemetry_plus_vision"
    assert cond2.weather.vision_lighting == "low_sun"
    assert cond2.weather.vision_visibility == "glare"
