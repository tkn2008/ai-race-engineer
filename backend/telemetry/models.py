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


class RadioEvent(BaseModel):
    id: str
    timestamp: float
    speaker: Literal["driver", "engineer"]
    priority: RadioPriority = RadioPriority.TACTICAL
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
