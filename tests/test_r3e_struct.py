import ctypes
import math

from backend.telemetry.r3e_struct import (
    R3EDriverData,
    R3EShared,
    shared_to_bundle,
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
    shared.vehicle_info.slot_id = 7
    shared.vehicle_info.class_id = 1703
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

    # Sentinel -1.0 for tire_wear should map to default 1.0 and mark tire_wear_available=False
    for i in range(4):
        shared.tire_wear[i] = -1.0
        shared.tire_grip[i] = 0.96
        shared.tire_on_mtrl[i] = 1

    # G-force fallback from local_acceleration when local_g_force is 0
    shared.player.local_acceleration.x = 9.80665 * 1.5
    shared.player.local_acceleration.z = -9.80665 * 0.8

    frame = shared_to_telemetry_frame(shared, timestamp=1234.5)
    assert frame.track_name == "Monza"
    assert frame.car_name == "Porsche 911 GT3 R"
    assert frame.player_slot_id == 7
    assert frame.player_class_id == 1703
    assert frame.lap_number == 3
    assert abs(frame.car_speed_kph - 180.0) < 0.01
    assert abs(frame.rpm - 6000.0) < 0.1
    assert frame.time_delta_best == 0.0
    assert frame.abs_active is True
    assert frame.tc_active is False
    assert frame.tire_temp_center.fl == 88.0
    assert frame.tire_temp_inner.fl == 91.0
    assert frame.tire_temp_outer.fl == 82.0
    assert frame.tire_wear.fl == 1.0
    assert frame.tire_wear_available is False
    assert abs(frame.lat_g - 1.5) < 0.01
    assert abs(frame.long_g - (-0.8)) < 0.01


def test_r3e_v36_abi_and_bundle_extraction():
    assert ctypes.sizeof(R3EDriverData) == 328
    assert R3EShared.num_cars.offset == 2008

    shared = R3EShared()
    shared.version_major = 3
    shared.version_minor = 6
    shared.layout_length = 4500.0
    shared.current_lap_valid = -1  # sentinel N/A -> False under == 1 check
    shared.vehicle_info.slot_id = 3
    shared.num_cars = 2
    shared.all_drivers_data_1[0].driver_info.slot_id = 1
    shared.all_drivers_data_1[0].driver_info.name = b"Max Rival"
    shared.all_drivers_data_1[0].place = 1
    shared.all_drivers_data_1[1].driver_info.slot_id = 3
    shared.all_drivers_data_1[1].driver_info.name = b"Player Driver"
    shared.all_drivers_data_1[1].place = 2
    shared.flags.sector_yellow[1] = 1
    shared.water_left = 12.0

    bundle = shared_to_bundle(shared, timestamp=2000.0)
    assert bundle.frame.current_lap_valid is False
    assert len(bundle.raw_rivals) == 2
    assert bundle.raw_rivals[0].driver_name == "Max Rival"
    assert bundle.raw_conditions is not None
    assert bundle.raw_conditions.sector_yellow == [0, 1, 0]
    assert bundle.raw_conditions.water_left == 12.0
