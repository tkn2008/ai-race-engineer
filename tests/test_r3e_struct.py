import ctypes
import math

from backend.telemetry.r3e_struct import (
    R3EDriverData,
    R3EShared,
    shared_to_telemetry_frame,
)


def test_r3e_struct_packing_and_conversion():
    shared = R3EShared()
    shared.version_major = 3
    shared.version_minor = 6
    shared.driver_data_size = ctypes.sizeof(R3EDriverData)
    shared.track_name = b"Monza"
    shared.layout_name = b"Grand Prix"
    shared.vehicle_info.name = b"Porsche 911 GT3 R"
    shared.layout_length = 5793.0
    shared.completed_laps = 2
    shared.current_lap_valid = 1
    shared.car_speed = 50.0  # 180 km/h
    shared.engine_rps = 200.0 * math.pi  # 6000 RPM
    shared.max_engine_rps = 250.0 * math.pi  # 7500 RPM
    shared.throttle = 0.85
    shared.brake = 0.0
    shared.gear = 4
    shared.time_delta_best_self = -1000.0  # N/A sentinel in R3E
    shared.aid_settings.abs = 5  # active
    shared.aid_settings.tc = 1   # armed, not active
    shared.fuel_left = 32.5
    shared.fuel_capacity = 100.0
    shared.fuel_per_lap = 3.1

    # Tire temps (FL index 0: outer=0, center=1, inner=2)
    shared.tire_temp[0].current_temp[0] = 82.0
    shared.tire_temp[0].current_temp[1] = 88.0
    shared.tire_temp[0].current_temp[2] = 91.0
    shared.tire_temp[0].optimal_temp = 85.0
    shared.tire_temp[0].hot_temp = 105.0
    shared.tire_temp[0].cold_temp = 60.0

    frame = shared_to_telemetry_frame(shared, timestamp=1234.5)
    assert frame.track_name == "Monza"
    assert frame.car_name == "Porsche 911 GT3 R"
    assert frame.lap_number == 3
    assert abs(frame.car_speed_kph - 180.0) < 0.01
    assert abs(frame.rpm - 6000.0) < 0.1
    assert frame.time_delta_best == 0.0
    assert frame.abs_active is True
    assert frame.tc_active is False
    assert frame.tire_temp_center.fl == 88.0
    assert frame.tire_temp_inner.fl == 91.0
    assert frame.tire_temp_outer.fl == 82.0
