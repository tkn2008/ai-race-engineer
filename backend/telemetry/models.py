from __future__ import annotations

from enum import Enum
from typing import Literal
from pydantic import BaseModel, Field


class WheelArray(BaseModel):
    fl: float = 0.0
    fr: float = 0.0
    rl: float = 0.0
    rr: float = 0.0

    def as_list(self) -> list[float]:
        return [self.fl, self.fr, self.rl, self.rr]


class TelemetryFrame(BaseModel):
    timestamp: float
    track_name: str = "Unknown Track"
    layout_name: str = "Default"
    car_name: str = "Unknown Car"
    session_type: int = 0  # 0=Practice, 1=Qualify, 2=Race, 3=Warmup
    session_phase: int = 5  # 5=Green
    in_menus: bool = False
    paused: bool = False
    in_pitlane: bool = False

    # Lap & track position
    completed_laps: int = 0
    lap_number: int = 1
    current_lap_valid: bool = True
    lap_time_current: float = 0.0
    lap_time_previous: float = -1.0
    lap_time_best: float = -1.0
    time_delta_best: float = 0.0
    track_length: float = 4000.0
    lap_distance: float = 0.0
    lap_distance_fraction: float = 0.0
    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 0.0

    # Driver inputs & powertrain
    car_speed_mps: float = 0.0
    car_speed_kph: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0
    clutch: float = 0.0
    steer_input: float = 0.0  # -1..1
    gear: int = 1
    rpm: float = 0.0
    max_rpm: float = 8000.0
    abs_active: bool = False
    tc_active: bool = False

    # Dynamics
    lat_g: float = 0.0
    long_g: float = 0.0
    vert_g: float = 0.0
    yaw_rate: float = 0.0
    suspension_deflection: WheelArray = Field(default_factory=WheelArray)
    ride_height: WheelArray = Field(default_factory=WheelArray)

    # Tires & Brakes
    tire_temp_center: WheelArray = Field(default_factory=WheelArray)
    tire_temp_inner: WheelArray = Field(default_factory=WheelArray)
    tire_temp_outer: WheelArray = Field(default_factory=WheelArray)
    tire_temp_optimal: WheelArray = Field(default_factory=lambda: WheelArray(fl=85, fr=85, rl=85, rr=85))
    tire_temp_hot: WheelArray = Field(default_factory=lambda: WheelArray(fl=105, fr=105, rl=105, rr=105))
    tire_temp_cold: WheelArray = Field(default_factory=lambda: WheelArray(fl=60, fr=60, rl=60, rr=60))
    tire_wear: WheelArray = Field(default_factory=lambda: WheelArray(fl=1.0, fr=1.0, rl=1.0, rr=1.0))  # 1.0=new, 0.0=worn
    tire_pressure_kpa: WheelArray = Field(default_factory=lambda: WheelArray(fl=180, fr=180, rl=180, rr=180))
    tire_speed_mps: WheelArray = Field(default_factory=WheelArray)
    brake_temp: WheelArray = Field(default_factory=lambda: WheelArray(fl=350, fr=350, rl=320, rr=320))
    brake_temp_hot: WheelArray = Field(default_factory=lambda: WheelArray(fl=750, fr=750, rl=750, rr=750))

    # Strategy & Field
    fuel_left: float = 40.0
    fuel_capacity: float = 80.0
    fuel_per_lap: float = 2.5
    position: int = 1
    num_cars: int = 1
    time_delta_front: float = -1.0
    time_delta_behind: float = -1.0
    pit_window_status: int = 0
    session_time_remaining: float = -1.0
    number_of_laps: int = -1
    yellow_flag: bool = False
    blue_flag: bool = False

    # Additive v2 fields
    player_name: str = ""
    player_slot_id: int = -1
    player_user_id: int = -1
    player_class_id: int = -1
    player_model_id: int = -1
    position_class: int = 1
    track_sector: int = 1
    lap_valid_state: int = 0  # 0=valid, 1=this_invalid, 2=this_and_next_invalid, -1=unknown
    tire_wear_available: bool = True
    fuel_available: bool = True
    game_in_replay: bool = False
    in_garage: bool = False
    game_using_vr: bool = False
    pit_limiter: bool = False
    headlights: int = -1
    tire_grip: WheelArray = Field(default_factory=lambda: WheelArray(fl=1.0, fr=1.0, rl=1.0, rr=1.0))
    tire_dirt: WheelArray = Field(default_factory=WheelArray)
    tire_flatspot: list[bool] = Field(default_factory=lambda: [False, False, False, False])
    tire_on_mtrl: list[int] = Field(default_factory=lambda: [1, 1, 1, 1])
    lap_time_delta_leader: float = 0.0
    lap_time_delta_leader_class: float = 0.0


class CornerDefinition(BaseModel):
    corner_id: int
    name: str
    start_m: float
    apex_m: float
    end_m: float
    direction: Literal["left", "right"]


class CornerMetrics(BaseModel):
    corner_id: int
    name: str
    lap_number: int
    entry_speed_kph: float
    min_speed_kph: float
    exit_speed_kph: float
    brake_point_m: float | None = None
    peak_brake_pct: float = 0.0
    trail_brake_score: float = 0.0  # 0..1 overlap of braking into turn-in
    throttle_on_m: float | None = None
    full_throttle_m: float | None = None
    time_in_corner_s: float = 0.0
    delta_vs_best_s: float = 0.0
    entry_delta_s: float = 0.0
    mid_delta_s: float = 0.0
    exit_delta_s: float = 0.0
    brake_point_diff_m: float | None = None  # positive = braked later than PB
    min_speed_diff_kph: float = 0.0  # negative = slower apex than PB
    front_lockup: bool = False
    rear_wheelspin: bool = False
    oversteer_corrections: int = 0


class StrategyMode(str, Enum):
    PUSH = "PUSH"
    MANAGE = "MANAGE"
    CONSERVE = "CONSERVE"
    BOX = "BOX"


class StrategyState(BaseModel):
    mode: StrategyMode = StrategyMode.MANAGE
    headline: str = "Collecting baseline stint data"
    reasons: list[str] = Field(default_factory=list)
    fuel_left_l: float = 0.0
    fuel_per_lap_l: float = 0.0
    laps_remaining_on_fuel: float = 0.0
    fuel_save_target_l_per_lap: float = 0.0
    tire_wear_pct: WheelArray = Field(default_factory=lambda: WheelArray(fl=100, fr=100, rl=100, rr=100))
    tire_deg_pct_per_lap: WheelArray = Field(default_factory=WheelArray)
    tire_temp_status: dict[str, str] = Field(default_factory=dict)  # optimal / cold / hot
    gap_front_s: float | None = None
    gap_front_trend_s_per_lap: float | None = None
    gap_behind_s: float | None = None
    gap_behind_trend_s_per_lap: float | None = None


class RadioPriority(str, Enum):
    CRITICAL = "critical"
    TACTICAL = "tactical"
    COACHING = "coaching"
    CHAT = "chat"


RadioCategory = Literal["strategy", "coaching", "rival", "conditions", "vision", "chat"]


class RadioEvent(BaseModel):
    id: str
    timestamp: float
    speaker: Literal["driver", "engineer", "system"]
    priority: RadioPriority = RadioPriority.TACTICAL
    category: RadioCategory = "strategy"
    text: str
    lap_number: int = 1
    spoken: bool = False


class DistanceSample(BaseModel):
    dist_m: float
    elapsed_s: float
    speed_kph: float
    throttle: float
    brake: float
    steer: float
    gear: int
    lat_g: float
    long_g: float
    pos_x: float
    pos_z: float
    delta_s: float = 0.0


class LapSummary(BaseModel):
    session_id: str
    lap_number: int
    lap_time_s: float
    valid: bool
    is_best: bool = False
    fuel_used_l: float = 0.0
    avg_tire_temp_c: WheelArray = Field(default_factory=WheelArray)
    end_tire_wear_pct: WheelArray = Field(default_factory=lambda: WheelArray(fl=100, fr=100, rl=100, rr=100))
    corners: list[CornerMetrics] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# v2 Raw Ingestion Boundary (TelemetryBundle)
# ---------------------------------------------------------------------------


class RawDriverEntry(BaseModel):
    slot_id: int
    user_id: int = -1
    driver_name: str = "Unknown"
    car_number: int = 0
    class_id: int = -1
    model_id: int = -1
    place: int = 0
    place_class: int = 0
    finish_status: int = -1
    lap_distance: float = 0.0
    lap_distance_fraction: float = 0.0
    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 0.0
    track_sector: int = 0
    completed_laps: int = 0
    current_lap_valid: int = 1
    lap_time_current_self: float = -1.0
    sector_time_current_self: list[float] = Field(default_factory=lambda: [-1.0, -1.0, -1.0])
    sector_time_previous_self: list[float] = Field(default_factory=lambda: [-1.0, -1.0, -1.0])
    sector_time_best_self: list[float] = Field(default_factory=lambda: [-1.0, -1.0, -1.0])
    time_delta_front: float = -1.0
    time_delta_behind: float = -1.0
    pitstop_status: int = -1
    in_pitlane: int = 0
    num_pitstops: int = 0
    car_speed_mps: float = 0.0
    tire_type_front: int = -1
    tire_type_rear: int = -1
    tire_subtype_front: int = -1
    tire_subtype_rear: int = -1
    drs_state: int = -1
    ptp_state: int = -1
    virtual_energy: float = -1.0
    penalties: dict[str, float] = Field(default_factory=dict)
    penalty_type: int = -1
    penalty_reason: int = -1
    engine_state: int = -1
    rating: float = -1.0
    reputation: float = -1.0


class RawConditionsData(BaseModel):
    # All 12 r3e_flags fields
    flag_yellow: int = -1
    flag_yellow_caused_it: int = -1
    flag_yellow_overtake: int = -1
    flag_yellow_positions_gained: int = -1
    sector_yellow: list[int] = Field(default_factory=lambda: [-1, -1, -1])
    closest_yellow_distance_into_track: float = -1.0
    flag_blue: int = -1
    flag_black: int = -1
    flag_green: int = -1
    flag_checkered: int = -1
    flag_white: int = -1
    flag_black_and_white: int = -1

    # Session metadata
    game_mode: int = -1
    session_type: int = -1
    session_phase: int = -1
    session_iteration: int = -1
    session_length_format: int = -1
    session_time_duration: float = -1.0
    session_time_remaining: float = -1.0
    number_of_laps: int = -1
    start_lights: int = -1
    start_mode: int = -1
    session_pit_speed_limit_mps: float = -1.0
    tire_wear_active: int = -1
    fuel_use_active: int = -1

    # Pit fields
    pit_window_status: int = -1
    pit_window_start: int = -1
    pit_window_end: int = -1
    pit_state: int = -1
    pit_action: int = -1
    pit_min_duration_left: float = -1.0
    num_pitstops: int = -1
    pit_limiter: int = -1

    # Penalties & incidents
    cut_track_warnings: int = -1
    penalties: dict[str, float] = Field(default_factory=dict)
    num_penalties: int = -1
    incident_points: int = -1
    max_incident_points: int = -1
    lap_valid_state: int = -1
    prev_lap_valid: int = -1

    # Damage (raw 0..1 where 1=healthy or -1=N/A in R3E)
    damage_engine: float = -1.0
    damage_transmission: float = -1.0
    damage_aerodynamics: float = -1.0
    damage_suspension: float = -1.0

    # Electronics & cooling
    drs_equipped: int = -1
    drs_available: int = -1
    drs_num_activations_left: int = -1
    drs_engaged: int = -1
    ptp_available: int = -1
    ptp_engaged: int = -1
    ptp_amount_left: int = -1
    water_left: float = -1.0  # Brake cooling water tank in liters (NOT weather)

    # Tires & lighting
    tire_type_front: int = -1
    tire_type_rear: int = -1
    tire_subtype_front: int = -1
    tire_subtype_rear: int = -1
    tire_grip: WheelArray = Field(default_factory=lambda: WheelArray(fl=1.0, fr=1.0, rl=1.0, rr=1.0))
    tire_dirt: WheelArray = Field(default_factory=WheelArray)
    tire_flatspot: list[bool] = Field(default_factory=lambda: [False, False, False, False])
    tire_on_mtrl: list[int] = Field(default_factory=lambda: [1, 1, 1, 1])
    headlights: int = -1

    # Start procedure (R3E 3.6)
    formation_speed_limit: float = -1.0
    formation_pace_floor: float = -1.0
    start_corridor_lap_distance: float = -1.0
    formation_side: int = -1
    formation_follow_slot_id: int = -1
    pitlane_start_delay_remaining: float = -1.0
    start_penalty_pending: int = -1


class TelemetryBundle(BaseModel):
    frame: TelemetryFrame
    raw_rivals: list[RawDriverEntry] = Field(default_factory=list)
    raw_conditions: RawConditionsData | None = None


# ---------------------------------------------------------------------------
# v2 Rivals Contracts
# ---------------------------------------------------------------------------


class RivalCar(BaseModel):
    slot_id: int
    user_id: int = -1
    driver_name: str
    car_number: int = 0
    class_id: int = -1
    model_id: int = -1
    position: int
    position_class: int
    is_player: bool = False
    same_class: bool = True
    completed_laps: int = 0
    lap_distance_m: float = 0.0
    lap_distance_fraction: float = 0.0
    track_sector: int = 1
    pos_x: float = 0.0
    pos_z: float = 0.0
    speed_kph: float = 0.0
    current_lap_valid: bool = True
    gap_to_player_s: float | None = None  # negative = AHEAD, positive = BEHIND
    gap_to_leader_s: float | None = None
    gap_mode: Literal["on_track_race", "leaderboard_best_lap", "distance_estimate"] = "on_track_race"
    closing_rate_s_per_lap: float | None = None  # positive = gap shrinking
    gap_trend: Literal["closing", "opening", "steady", "unknown"] = "unknown"
    est_laps_to_catch: float | None = None
    relative_distance_m: float = 0.0  # >0 = rival physically ahead on track
    distance_3d_m: float | None = None
    last_lap_s: float | None = None
    best_lap_s: float | None = None
    current_sector_times_s: list[float | None] = Field(default_factory=lambda: [None, None, None])
    best_sector_times_s: list[float | None] = Field(default_factory=lambda: [None, None, None])
    pace_delta_vs_player_s: float | None = None
    tire_compound_front: str = "Unknown"
    tire_compound_rear: str = "Unknown"
    in_pitlane: bool = False
    num_pitstops: int = 0
    pitstop_status: Literal["unavailable", "two_tyres_unserved", "four_tyres_unserved", "served"] = "unavailable"
    has_penalty: bool = False
    penalty_label: str | None = None
    drs_active: bool = False
    ptp_active: bool = False
    virtual_energy: float | None = None
    finish_status: str = "racing"
    lapped_relation: Literal["same_lap", "lapping_player", "lapped_by_player"] = "same_lap"
    rating: float | None = None
    reputation: float | None = None


class RivalsSummary(BaseModel):
    total_cars: int = 1
    class_cars: int = 1
    player_slot_id: int = -1
    player_position: int = 1
    player_position_class: int = 1
    session_gap_mode: Literal["on_track_race", "leaderboard_best_lap", "distance_estimate"] = "on_track_race"
    gap_to_leader_s: float | None = None
    gap_to_class_leader_s: float | None = None
    leader_overall: RivalCar | None = None
    leader_class: RivalCar | None = None
    car_ahead: RivalCar | None = None
    car_behind: RivalCar | None = None
    class_ahead: RivalCar | None = None
    class_behind: RivalCar | None = None
    battle_status: Literal["clear", "hunting", "under_pressure", "side_by_side", "blue_flag_traffic"] = "clear"
    battle_headline: str | None = None
    nearby_traffic: list[RivalCar] = Field(default_factory=list)
    relative_cars: list[RivalCar] = Field(default_factory=list)
    standings: list[RivalCar] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# v2 Weather, Track & Session Conditions Contracts
# ---------------------------------------------------------------------------


class FlagState(BaseModel):
    green: bool = True
    yellow: bool = False
    yellow_caused_it: bool = False
    yellow_overtake_allowed: bool = True
    yellow_positions_gained: int = 0
    sector_yellows: list[bool] = Field(default_factory=lambda: [False, False, False])
    closest_yellow_dist_m: float | None = None
    blue: bool = False
    white: bool = False
    black: bool = False
    black_and_white: int = 0
    black_and_white_reason: str | None = None
    checkered: bool = False


class StartProcedureState(BaseModel):
    formation_speed_limit_kph: float | None = None
    formation_pace_floor_kph: float | None = None
    start_corridor_lap_distance_m: float | None = None
    formation_side: Literal["left", "right", "unavailable"] = "unavailable"
    formation_follow_slot_id: int | None = None
    pitlane_start_delay_remaining_s: float | None = None
    start_penalty_pending: Literal["none", "jumped_start", "wrong_side", "unavailable"] = "unavailable"


class WeatherConditionsState(BaseModel):
    telemetry_weather_available: bool = False
    sensor_availability: dict[str, bool] = Field(
        default_factory=lambda: {
            "air_temp": False,
            "track_temp": False,
            "rain": False,
            "track_wetness": False,
            "wind": False,
            "tire_surface_material": True,
            "tire_grip_proxy": True,
            "tire_thermal_proxy": True,
        }
    )
    air_temp_c: float | None = None
    track_temp_c: float | None = None
    rain_intensity: float | None = None
    wind_kph: float | None = None
    thermal_proxy_summary: str = "Tires nominal"
    vision_lighting: Literal["bright_day", "overcast", "low_sun", "dim", "unknown"] = "unknown"
    vision_visibility: Literal["clear", "glare", "hazy", "unknown"] = "unknown"
    vision_surface_cue: str | None = None
    vision_summary: str | None = None
    vision_updated_at: float | None = None
    provenance: Literal["telemetry_only", "telemetry_plus_vision", "unavailable"] = "telemetry_only"


SurfaceName = Literal["unknown", "none", "tarmac", "grass", "dirt", "gravel", "rumble", "concrete"]


class SessionConditions(BaseModel):
    session_type: Literal["unknown", "practice", "qualify", "race", "warmup"] = "unknown"
    session_phase: Literal["unknown", "garage", "gridwalk", "formation", "countdown", "green", "checkered"] = "unknown"
    session_length_format: Literal["unknown", "time", "laps", "time_and_laps"] = "unknown"
    game_mode: str = "unknown"
    session_time_duration_s: float | None = None
    session_time_remaining_s: float | None = None
    laps_total: int | None = None
    laps_remaining: int | None = None
    estimated_laps_remaining: float | None = None
    start_lights: int | None = None
    start_mode: str = "unknown"
    flags: FlagState = Field(default_factory=FlagState)
    pit_window_status: Literal["unavailable", "disabled", "closed", "open", "stopped", "completed"] = "unavailable"
    pit_window_start: int | None = None
    pit_window_end: int | None = None
    pit_speed_limit_kph: float | None = None
    pit_limiter_active: bool = False
    pit_state: str = "none"
    pit_actions: list[str] = Field(default_factory=list)
    pit_min_duration_left_s: float | None = None
    num_pitstops: int = 0
    fuel_multiplier: int | None = None
    tire_wear_multiplier: int | None = None
    cut_track_warnings: int = 0
    incident_points: int | None = None
    max_incident_points: int | None = None
    lap_valid_state: Literal["valid", "this_invalid", "this_and_next_invalid", "unknown"] = "valid"
    active_penalties: list[str] = Field(default_factory=list)
    active_penalty: str | None = None
    drs_available: bool = False
    drs_engaged: bool = False
    drs_activations_left: int | None = None
    drs_unlimited: bool = False
    ptp_available: bool = False
    ptp_active: bool = False
    ptp_activations_left: int | None = None
    brake_water_left_l: float | None = None
    player_tire_compound_front: str = "Unknown"
    player_tire_compound_rear: str = "Unknown"
    tire_grip: WheelArray = Field(default_factory=lambda: WheelArray(fl=1.0, fr=1.0, rl=1.0, rr=1.0))
    tire_dirt: WheelArray = Field(default_factory=WheelArray)
    tire_flatspot: dict[str, bool] = Field(default_factory=lambda: {"fl": False, "fr": False, "rl": False, "rr": False})
    wheel_surface: dict[str, SurfaceName] = Field(
        default_factory=lambda: {"fl": "tarmac", "fr": "tarmac", "rl": "tarmac", "rr": "tarmac"}
    )
    off_track_wheels: int = 0
    damage_pct: dict[str, float | None] = Field(
        default_factory=lambda: {"engine": None, "transmission": None, "aerodynamics": None, "suspension": None}
    )
    headlights: Literal["unavailable", "off", "on", "strobing"] = "unavailable"
    start_procedure: StartProcedureState = Field(default_factory=StartProcedureState)
    weather: WeatherConditionsState = Field(default_factory=WeatherConditionsState)


# ---------------------------------------------------------------------------
# v2 RaceRoom-ONLY Local Vision Contracts
# ---------------------------------------------------------------------------


VisionGuardState = Literal[
    "disabled",
    "active_raceroom",
    "paused_not_raceroom",
    "raceroom_not_running",
    "raceroom_minimized",
    "raceroom_cloaked",
    "window_too_small",
    "process_query_failed",
    "paused_in_menus",
    "paused_not_driving",
    "focus_lost_mid_capture",
    "capture_black_frame_hint_borderless",
    "capture_vr_monitor_view_off",
    "capture_failed",
    "unsupported_platform",
]


class VisionConfig(BaseModel):
    enabled: bool = False
    passive_enabled: bool = False
    passive_interval_s: float = Field(default=15.0, ge=5.0)
    passive_on_track_only: bool = True
    min_speed_kph: float = 25.0
    model: str = "qwen2.5vl:7b"
    allowed_processes: list[str] = Field(default_factory=lambda: ["RRRE64.exe", "RRRE.exe"])
    require_foreground: bool = True
    max_image_width: int = 1024
    jpeg_quality: int = 80
    keep_alive: str = "2m"
    timeout_s: float = 15.0
    save_frames_to_disk: bool = False
    speak_passive_insights: bool = False
    passive_radio_cooldown_s: float = 60.0


class VisionGuardResult(BaseModel):
    allowed: bool
    state: VisionGuardState
    reason: str
    hwnd: int | None = None
    pid: int | None = None
    verified_process: str | None = None
    client_width: int = 0
    client_height: int = 0


class VisionAuditEntry(BaseModel):
    timestamp: float
    trigger: Literal["passive", "manual", "radio"]
    allowed: bool
    state: VisionGuardState
    reason: str
    verified_process: str | None = None
    latency_ms: int | None = None


class VisionStatus(BaseModel):
    guard_state: VisionGuardState = "disabled"
    guard_reason: str = "Vision disabled"
    capture_allowed: bool = False
    verified_process: str | None = None
    analyzing: bool = False
    ollama_online: bool = False
    ollama_vision_ready: bool = False
    model_supports_vision: bool | None = None
    available_vision_models: list[str] = Field(default_factory=list)
    last_capture_at: float | None = None
    last_error: str | None = None
    audit_log: list[VisionAuditEntry] = Field(default_factory=list)
    config: VisionConfig = Field(default_factory=VisionConfig)


class VisionTelemetryContext(BaseModel):
    speed_kph: float = 0.0
    throttle: float = 0.0
    brake: float = 0.0
    steer: float = 0.0
    gear: int = 1
    delta_vs_best_s: float = 0.0
    lat_g: float = 0.0
    abs_active: bool = False
    tc_active: bool = False
    off_track_wheels: int = 0


class VisionEvaluation(BaseModel):
    id: str
    timestamp: float
    trigger: Literal["passive", "manual", "radio"]
    lap_number: int = 1
    lap_distance_m: float = 0.0
    corner_name: str | None = None
    driving_score: int | None = None
    driving_line_rating: Literal[
        "optimal", "slightly_off", "wide", "early_apex", "late_apex", "straight", "unknown"
    ] = "unknown"
    apex_verdict: Literal["early", "hit", "late", "missed", "straight", "unknown"] = "unknown"
    entry_line: str = ""
    apex_note: str = ""
    exit_usage: str = ""
    curb_usage: str = ""
    track_limits_status: Literal["clean", "borderline", "off_track", "unknown"] = "unknown"
    track_limits_note: str = ""
    traffic_assessment: str = ""
    consistency_note: str = ""
    coaching_tip: str = ""
    visual_lighting: Literal["bright_day", "overcast", "low_sun", "dim", "unknown"] = "unknown"
    visual_visibility: Literal["clear", "glare", "hazy", "unknown"] = "unknown"
    observed_conditions: str | None = None
    confidence: float = 0.0
    telemetry_context: VisionTelemetryContext = Field(default_factory=VisionTelemetryContext)
    model: str = ""
    latency_ms: int = 0
    verified_process: str = ""


class VisionAnalyzeResponse(BaseModel):
    ok: bool
    evaluation: VisionEvaluation | None = None
    skipped_reason: str | None = None
    status: VisionStatus
