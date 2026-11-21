from __future__ import annotations

import ctypes
import math
from backend.telemetry.models import TelemetryFrame, WheelArray

R3E_SHARED_MEMORY_NAME = "$R3E"
R3E_VERSION_MAJOR = 3
R3E_VERSION_MINOR = 6
R3E_NUM_DRIVERS_MAX = 128
R3E_TIRE_INDEX_MAX = 4
R3E_TIRE_TEMP_INDEX_MAX = 3
R3E_PIT_MENU_MAX = 12


class R3EVec3F32(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("x", ctypes.c_float), ("y", ctypes.c_float), ("z", ctypes.c_float)]


class R3EVec3F64(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double), ("z", ctypes.c_double)]


class R3EOriF32(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("pitch", ctypes.c_float), ("yaw", ctypes.c_float), ("roll", ctypes.c_float)]


class R3ESectorStarts(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("sector1", ctypes.c_float), ("sector2", ctypes.c_float), ("sector3", ctypes.c_float)]


class R3EPlayerData(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("user_id", ctypes.c_int32),
        ("game_simulation_ticks", ctypes.c_int32),
        ("game_simulation_time", ctypes.c_double),
        ("position", R3EVec3F64),
        ("velocity", R3EVec3F64),
        ("local_velocity", R3EVec3F64),
        ("acceleration", R3EVec3F64),
        ("local_acceleration", R3EVec3F64),
        ("orientation", R3EVec3F64),
        ("rotation", R3EVec3F64),
        ("angular_acceleration", R3EVec3F64),
        ("angular_velocity", R3EVec3F64),
        ("local_angular_velocity", R3EVec3F64),
        ("local_g_force", R3EVec3F64),
        ("steering_force", ctypes.c_double),
        ("steering_force_percentage", ctypes.c_double),
        ("engine_torque", ctypes.c_double),
        ("current_downforce", ctypes.c_double),
        ("voltage", ctypes.c_double),
        ("ers_level", ctypes.c_double),
        ("power_mgu_h", ctypes.c_double),
        ("power_mgu_k", ctypes.c_double),
        ("torque_mgu_k", ctypes.c_double),
        ("suspension_deflection", ctypes.c_double * R3E_TIRE_INDEX_MAX),
        ("suspension_velocity", ctypes.c_double * R3E_TIRE_INDEX_MAX),
        ("camber", ctypes.c_double * R3E_TIRE_INDEX_MAX),
        ("ride_height", ctypes.c_double * R3E_TIRE_INDEX_MAX),
        ("front_wing_height", ctypes.c_double),
        ("front_roll_angle", ctypes.c_double),
        ("rear_roll_angle", ctypes.c_double),
        ("third_spring_suspension_deflection_front", ctypes.c_double),
        ("third_spring_suspension_velocity_front", ctypes.c_double),
        ("third_spring_suspension_deflection_rear", ctypes.c_double),
        ("third_spring_suspension_velocity_rear", ctypes.c_double),
        ("unused1", ctypes.c_double),
        ("unused2", ctypes.c_double),
        ("unused3", ctypes.c_double),
    ]


class R3EFlags(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("yellow", ctypes.c_int32),
        ("yellowCausedIt", ctypes.c_int32),
        ("yellowOvertake", ctypes.c_int32),
        ("yellowPositionsGained", ctypes.c_int32),
        ("sector_yellow", ctypes.c_int32 * 3),
        ("closest_yellow_distance_into_track", ctypes.c_float),
        ("blue", ctypes.c_int32),
        ("black", ctypes.c_int32),
        ("green", ctypes.c_int32),
        ("checkered", ctypes.c_int32),
        ("white", ctypes.c_int32),
        ("black_and_white", ctypes.c_int32),
    ]


class R3ECarDamage(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("engine", ctypes.c_float),
        ("transmission", ctypes.c_float),
        ("aerodynamics", ctypes.c_float),
        ("suspension", ctypes.c_float),
        ("unused1", ctypes.c_float),
        ("unused2", ctypes.c_float),
    ]


class R3ECutTrackPenalties(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("drive_through", ctypes.c_float),
        ("stop_and_go", ctypes.c_float),
        ("pit_stop", ctypes.c_float),
        ("time_deduction", ctypes.c_float),
        ("slow_down", ctypes.c_float),
    ]


class R3EDrs(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("equipped", ctypes.c_int32),
        ("available", ctypes.c_int32),
        ("numActivationsLeft", ctypes.c_int32),
        ("engaged", ctypes.c_int32),
    ]


class R3EPushToPass(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("available", ctypes.c_int32),
        ("engaged", ctypes.c_int32),
        ("amount_left", ctypes.c_int32),
        ("engaged_time_left", ctypes.c_float),
        ("wait_time_left", ctypes.c_float),
    ]


class R3ETireTemp(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("current_temp", ctypes.c_float * R3E_TIRE_TEMP_INDEX_MAX),
        ("optimal_temp", ctypes.c_float),
        ("cold_temp", ctypes.c_float),
        ("hot_temp", ctypes.c_float),
    ]


class R3EBrakeTemp(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("current_temp", ctypes.c_float),
        ("optimal_temp", ctypes.c_float),
        ("cold_temp", ctypes.c_float),
        ("hot_temp", ctypes.c_float),
    ]


class R3EAidSettings(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("abs", ctypes.c_int32),
        ("tc", ctypes.c_int32),
        ("esp", ctypes.c_int32),
        ("countersteer", ctypes.c_int32),
        ("cornering", ctypes.c_int32),
    ]


class R3EDriverInfo(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("name", ctypes.c_char * 64),
        ("car_number", ctypes.c_int32),
        ("class_id", ctypes.c_int32),
        ("model_id", ctypes.c_int32),
        ("team_id", ctypes.c_int32),
        ("livery_id", ctypes.c_int32),
        ("manufacturer_id", ctypes.c_int32),
        ("user_id", ctypes.c_int32),
        ("slot_id", ctypes.c_int32),
        ("class_performance_index", ctypes.c_int32),
        ("engine_type", ctypes.c_int32),
        ("car_width", ctypes.c_float),
        ("car_length", ctypes.c_float),
        ("rating", ctypes.c_float),
        ("reputation", ctypes.c_float),
        ("unused1", ctypes.c_float),
        ("unused2", ctypes.c_float),
    ]


class R3EDriverData(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("driver_info", R3EDriverInfo),
        ("finish_status", ctypes.c_int32),
        ("place", ctypes.c_int32),
        ("place_class", ctypes.c_int32),
        ("lap_distance", ctypes.c_float),
        ("lap_distance_fraction", ctypes.c_float),
        ("position", R3EVec3F32),
        ("track_sector", ctypes.c_int32),
        ("completed_laps", ctypes.c_int32),
        ("current_lap_valid", ctypes.c_int32),
        ("lap_time_current_self", ctypes.c_float),
        ("sector_time_current_self", ctypes.c_float * 3),
        ("sector_time_previous_self", ctypes.c_float * 3),
        ("sector_time_best_self", ctypes.c_float * 3),
        ("time_delta_front", ctypes.c_float),
        ("time_delta_behind", ctypes.c_float),
        ("pitstop_status", ctypes.c_int32),
        ("in_pitlane", ctypes.c_int32),
        ("num_pitstops", ctypes.c_int32),
        ("penalties", R3ECutTrackPenalties),
        ("car_speed", ctypes.c_float),
        ("tire_type_front", ctypes.c_int32),
        ("tire_type_rear", ctypes.c_int32),
        ("tire_subtype_front", ctypes.c_int32),
        ("tire_subtype_rear", ctypes.c_int32),
        ("base_penalty_weight", ctypes.c_float),
        ("aid_penalty_weight", ctypes.c_float),
        ("drs_state", ctypes.c_int32),
        ("ptp_state", ctypes.c_int32),
        ("virtual_energy", ctypes.c_float),
        ("penaltyType", ctypes.c_int32),
        ("penaltyReason", ctypes.c_int32),
        ("engineState", ctypes.c_int32),
        ("orientation", R3EVec3F32),
        ("start_group", ctypes.c_int32),
        ("start_phase", ctypes.c_int32),
        ("formation_slot", ctypes.c_int32),
    ]


class R3EShared(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("version_major", ctypes.c_int32),
        ("version_minor", ctypes.c_int32),
        ("all_drivers_offset", ctypes.c_int32),
        ("driver_data_size", ctypes.c_int32),
        ("game_mode", ctypes.c_int32),
        ("game_paused", ctypes.c_int32),
        ("game_in_menus", ctypes.c_int32),
        ("game_in_replay", ctypes.c_int32),
        ("game_using_vr", ctypes.c_int32),
        ("game_player_in_garage", ctypes.c_int32),
        ("player", R3EPlayerData),
        ("track_name", ctypes.c_char * 64),
        ("layout_name", ctypes.c_char * 64),
        ("track_id", ctypes.c_int32),
        ("layout_id", ctypes.c_int32),
        ("layout_length", ctypes.c_float),
        ("sector_start_factors", R3ESectorStarts),
        ("race_session_laps", ctypes.c_int32 * 3),
        ("race_session_minutes", ctypes.c_int32 * 3),
        ("event_index", ctypes.c_int32),
        ("session_type", ctypes.c_int32),
        ("session_iteration", ctypes.c_int32),
        ("session_length_format", ctypes.c_int32),
        ("session_pit_speed_limit", ctypes.c_float),
        ("session_phase", ctypes.c_int32),
        ("start_lights", ctypes.c_int32),
        ("tire_wear_active", ctypes.c_int32),
        ("fuel_use_active", ctypes.c_int32),
        ("number_of_laps", ctypes.c_int32),
        ("session_time_duration", ctypes.c_float),
        ("session_time_remaining", ctypes.c_float),
        ("max_incident_points", ctypes.c_int32),
        ("start_mode", ctypes.c_int32),
        ("start_group_count", ctypes.c_int32),
        ("pit_window_status", ctypes.c_int32),
        ("pit_window_start", ctypes.c_int32),
        ("pit_window_end", ctypes.c_int32),
        ("in_pitlane", ctypes.c_int32),
        ("pit_menu_selection", ctypes.c_int32),
        ("pit_menu_state", ctypes.c_int32 * R3E_PIT_MENU_MAX),
        ("pit_state", ctypes.c_int32),
        ("pit_total_duration", ctypes.c_float),
        ("pit_elapsed_time", ctypes.c_float),
        ("pit_action", ctypes.c_int32),
        ("num_pitstops", ctypes.c_int32),
        ("pit_min_duration_total", ctypes.c_float),
        ("pit_min_duration_left", ctypes.c_float),
        ("flags", R3EFlags),
        ("position", ctypes.c_int32),
        ("position_class", ctypes.c_int32),
        ("finish_status", ctypes.c_int32),
        ("cut_track_warnings", ctypes.c_int32),
        ("penalties", R3ECutTrackPenalties),
        ("num_penalties", ctypes.c_int32),
        ("completed_laps", ctypes.c_int32),
        ("current_lap_valid", ctypes.c_int32),
        ("track_sector", ctypes.c_int32),
        ("lap_distance", ctypes.c_float),
        ("lap_distance_fraction", ctypes.c_float),
        ("lap_time_best_leader", ctypes.c_float),
        ("lap_time_best_leader_class", ctypes.c_float),
        ("session_best_lap_sector_times", ctypes.c_float * 3),
        ("lap_time_best_self", ctypes.c_float),
        ("sector_time_best_self", ctypes.c_float * 3),
        ("lap_time_previous_self", ctypes.c_float),
        ("sector_time_previous_self", ctypes.c_float * 3),
        ("lap_time_current_self", ctypes.c_float),
        ("sector_time_current_self", ctypes.c_float * 3),
        ("lap_time_delta_leader", ctypes.c_float),
        ("lap_time_delta_leader_class", ctypes.c_float),
        ("time_delta_front", ctypes.c_float),
        ("time_delta_behind", ctypes.c_float),
        ("time_delta_best_self", ctypes.c_float),
        ("best_individual_sector_time_self", ctypes.c_float * 3),
        ("best_individual_sector_time_leader", ctypes.c_float * 3),
        ("best_individual_sector_time_leader_class", ctypes.c_float * 3),
        ("incident_points", ctypes.c_int32),
        ("lap_valid_state", ctypes.c_int32),
        ("prev_lap_valid", ctypes.c_int32),
        ("discharge_rate", ctypes.c_float),
        ("brake_regen", ctypes.c_float),
        ("unused1", ctypes.c_float),
        ("vehicle_info", R3EDriverInfo),
        ("player_name", ctypes.c_char * 64),
        ("control_type", ctypes.c_int32),
        ("car_speed", ctypes.c_float),
        ("engine_rps", ctypes.c_float),
        ("max_engine_rps", ctypes.c_float),
        ("upshift_rps", ctypes.c_float),
        ("gear", ctypes.c_int32),
        ("num_gears", ctypes.c_int32),
        ("car_cg_location", R3EVec3F32),
        ("car_orientation", R3EOriF32),
        ("local_acceleration", R3EVec3F32),
        ("total_mass", ctypes.c_float),
        ("fuel_left", ctypes.c_float),
        ("fuel_capacity", ctypes.c_float),
        ("fuel_per_lap", ctypes.c_float),
        ("virtual_energy_left", ctypes.c_float),
        ("virtual_energy_capacity", ctypes.c_float),
        ("virtual_energy_per_lap", ctypes.c_float),
        ("engine_temp", ctypes.c_float),
        ("engine_oil_temp", ctypes.c_float),
        ("fuel_pressure", ctypes.c_float),
        ("engine_oil_pressure", ctypes.c_float),
        ("turbo_pressure", ctypes.c_float),
        ("throttle", ctypes.c_float),
        ("throttle_raw", ctypes.c_float),
        ("brake", ctypes.c_float),
        ("brake_raw", ctypes.c_float),
        ("clutch", ctypes.c_float),
        ("clutch_raw", ctypes.c_float),
        ("steer_input_raw", ctypes.c_float),
        ("steer_lock_degrees", ctypes.c_int32),
        ("steer_wheel_range_degrees", ctypes.c_int32),
        ("aid_settings", R3EAidSettings),
        ("drs", R3EDrs),
        ("pit_limiter", ctypes.c_int32),
        ("push_to_pass", R3EPushToPass),
        ("brake_bias", ctypes.c_float),
        ("drs_numActivationsTotal", ctypes.c_int32),
        ("ptp_numActivationsTotal", ctypes.c_int32),
        ("battery_soc", ctypes.c_float),
        ("water_left", ctypes.c_float),
        ("abs_setting", ctypes.c_int32),
        ("headlights", ctypes.c_int32),
        ("steer_wheel_max_rotation", ctypes.c_int32),
        ("tire_type", ctypes.c_int32),
        ("tire_rps", ctypes.c_float * R3E_TIRE_INDEX_MAX),
        ("tire_speed", ctypes.c_float * R3E_TIRE_INDEX_MAX),
        ("tire_grip", ctypes.c_float * R3E_TIRE_INDEX_MAX),
        ("tire_wear", ctypes.c_float * R3E_TIRE_INDEX_MAX),
        ("tire_flatspot", ctypes.c_int32 * R3E_TIRE_INDEX_MAX),
        ("tire_pressure", ctypes.c_float * R3E_TIRE_INDEX_MAX),
        ("tire_dirt", ctypes.c_float * R3E_TIRE_INDEX_MAX),
        ("tire_temp", R3ETireTemp * R3E_TIRE_INDEX_MAX),
        ("tire_type_front", ctypes.c_int32),
        ("tire_type_rear", ctypes.c_int32),
        ("tire_subtype_front", ctypes.c_int32),
        ("tire_subtype_rear", ctypes.c_int32),
        ("brake_temp", R3EBrakeTemp * R3E_TIRE_INDEX_MAX),
        ("brake_pressure", ctypes.c_float * R3E_TIRE_INDEX_MAX),
        ("traction_control_setting", ctypes.c_int32),
        ("engine_map_setting", ctypes.c_int32),
        ("engine_brake_setting", ctypes.c_int32),
        ("traction_control_percent", ctypes.c_float),
        ("tire_on_mtrl", ctypes.c_int32 * R3E_TIRE_INDEX_MAX),
        ("tire_load", ctypes.c_float * R3E_TIRE_INDEX_MAX),
        ("car_damage", R3ECarDamage),
        ("num_cars", ctypes.c_int32),
        ("all_drivers_data_1", R3EDriverData * R3E_NUM_DRIVERS_MAX),
        ("formation_speed_limit", ctypes.c_float),
        ("formation_pace_floor", ctypes.c_float),
        ("start_corridor_lap_distance", ctypes.c_float),
        ("formation_side", ctypes.c_int32),
        ("formation_follow_slot_id", ctypes.c_int32),
        ("pitlane_start_delay_remaining", ctypes.c_float),
        ("start_penalty_pending", ctypes.c_int32),
    ]


def _decode_cstr(raw: bytes) -> str:
    return raw.split(b"\x00", 1)[0].decode("utf-8", errors="replace").strip() or "Unknown"


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, v)) if v >= 0.0 else 0.0


def _wheel_from_seq(seq, default: float = 0.0) -> WheelArray:
    vals = [float(seq[i]) if float(seq[i]) > -900 else default for i in range(4)]
    return WheelArray(fl=vals[0], fr=vals[1], rl=vals[2], rr=vals[3])


def shared_to_telemetry_frame(shared: R3EShared, timestamp: float) -> TelemetryFrame:
    speed_mps = max(0.0, float(shared.car_speed))
    rps_to_rpm = 60.0 / (2.0 * math.pi)
    completed_laps = max(0, int(shared.completed_laps))
    track_len = float(shared.layout_length) if shared.layout_length > 10.0 else 4000.0
    lap_dist = max(0.0, float(shared.lap_distance))

    def _tire_temp_idx(idx: int, attr: str, sub: int | None = None, default: float = 80.0) -> float:
        t = shared.tire_temp[idx]
        val = float(t.current_temp[sub]) if sub is not None else float(getattr(t, attr))
        return val if val > -1.0 else default

    def _brake_temp(attr: str, default: float = 300.0) -> WheelArray:
        vals = []
        for i in range(4):
            v = float(getattr(shared.brake_temp[i], attr))
            vals.append(v if v > -1.0 else default)
        return WheelArray(fl=vals[0], fr=vals[1], rl=vals[2], rr=vals[3])

    time_delta_best = float(shared.time_delta_best_self)
    if time_delta_best <= -999.0:
        time_delta_best = 0.0

    return TelemetryFrame(
        timestamp=timestamp,
        track_name=_decode_cstr(shared.track_name),
        layout_name=_decode_cstr(shared.layout_name),
        car_name=_decode_cstr(shared.vehicle_info.name),
        session_type=int(shared.session_type),
        session_phase=int(shared.session_phase),
        in_menus=bool(shared.game_in_menus == 1),
        paused=bool(shared.game_paused == 1),
        in_pitlane=bool(shared.in_pitlane == 1),
        completed_laps=completed_laps,
        lap_number=completed_laps + 1,
        current_lap_valid=bool(shared.current_lap_valid != 0),
        lap_time_current=max(0.0, float(shared.lap_time_current_self)),
        lap_time_previous=float(shared.lap_time_previous_self),
        lap_time_best=float(shared.lap_time_best_self),
        time_delta_best=time_delta_best,
        track_length=track_len,
        lap_distance=lap_dist,
        lap_distance_fraction=max(0.0, min(1.0, float(shared.lap_distance_fraction))),
        pos_x=float(shared.car_cg_location.x),
        pos_y=float(shared.car_cg_location.y),
        pos_z=float(shared.car_cg_location.z),
        car_speed_mps=speed_mps,
        car_speed_kph=speed_mps * 3.6,
        throttle=_clamp01(float(shared.throttle)),
        brake=_clamp01(float(shared.brake)),
        clutch=_clamp01(float(shared.clutch)),
        steer_input=max(-1.0, min(1.0, float(shared.steer_input_raw))),
        gear=int(shared.gear),
        rpm=max(0.0, float(shared.engine_rps) * rps_to_rpm),
        max_rpm=max(1000.0, float(shared.max_engine_rps) * rps_to_rpm),
        abs_active=bool(shared.aid_settings.abs == 5),
        tc_active=bool(shared.aid_settings.tc == 5),
        # R3E local_g_force is already in g's (+X = left, +Y = up, +Z = back); if unavailable fallback to local_acceleration / 9.81
        lat_g=float(shared.player.local_g_force.x),
        long_g=float(shared.player.local_g_force.z),
        vert_g=float(shared.player.local_g_force.y),
        yaw_rate=float(shared.player.local_angular_velocity.y),
        suspension_deflection=_wheel_from_seq(shared.player.suspension_deflection),
        ride_height=_wheel_from_seq(shared.player.ride_height),
        tire_temp_inner=WheelArray(
            fl=_tire_temp_idx(0, "current_temp", 2),
            fr=_tire_temp_idx(1, "current_temp", 0),
            rl=_tire_temp_idx(2, "current_temp", 2),
            rr=_tire_temp_idx(3, "current_temp", 0),
        ),
        tire_temp_center=WheelArray(
            fl=_tire_temp_idx(0, "current_temp", 1),
            fr=_tire_temp_idx(1, "current_temp", 1),
            rl=_tire_temp_idx(2, "current_temp", 1),
            rr=_tire_temp_idx(3, "current_temp", 1),
        ),
        tire_temp_outer=WheelArray(
            fl=_tire_temp_idx(0, "current_temp", 0),
            fr=_tire_temp_idx(1, "current_temp", 2),
            rl=_tire_temp_idx(2, "current_temp", 0),
            rr=_tire_temp_idx(3, "current_temp", 2),
        ),
        tire_temp_optimal=WheelArray(
            fl=_tire_temp_idx(0, "optimal_temp", default=85.0),
            fr=_tire_temp_idx(1, "optimal_temp", default=85.0),
            rl=_tire_temp_idx(2, "optimal_temp", default=85.0),
            rr=_tire_temp_idx(3, "optimal_temp", default=85.0),
        ),
        tire_temp_hot=WheelArray(
            fl=_tire_temp_idx(0, "hot_temp", default=105.0),
            fr=_tire_temp_idx(1, "hot_temp", default=105.0),
            rl=_tire_temp_idx(2, "hot_temp", default=105.0),
            rr=_tire_temp_idx(3, "hot_temp", default=105.0),
        ),
        tire_temp_cold=WheelArray(
            fl=_tire_temp_idx(0, "cold_temp", default=60.0),
            fr=_tire_temp_idx(1, "cold_temp", default=60.0),
            rl=_tire_temp_idx(2, "cold_temp", default=60.0),
            rr=_tire_temp_idx(3, "cold_temp", default=60.0),
        ),
        tire_wear=_wheel_from_seq(shared.tire_wear, default=1.0),
        tire_pressure_kpa=_wheel_from_seq(shared.tire_pressure, default=180.0),
        tire_speed_mps=_wheel_from_seq(shared.tire_speed, default=speed_mps),
        brake_temp=_brake_temp("current_temp", default=300.0),
        brake_temp_hot=_brake_temp("hot_temp", default=750.0),
        fuel_left=max(0.0, float(shared.fuel_left)),
        fuel_capacity=max(1.0, float(shared.fuel_capacity)),
        fuel_per_lap=max(0.0, float(shared.fuel_per_lap)),
        position=max(1, int(shared.position)),
        num_cars=max(1, int(shared.num_cars)),
        time_delta_front=float(shared.time_delta_front),
        time_delta_behind=float(shared.time_delta_behind),
        pit_window_status=int(shared.pit_window_status),
        session_time_remaining=float(shared.session_time_remaining),
        number_of_laps=int(shared.number_of_laps),
        yellow_flag=bool(shared.flags.yellow == 1),
        blue_flag=bool(shared.flags.blue == 1),
    )
