from __future__ import annotations

from backend.analysis.rival_tracker import decode_tire_compound
from backend.analysis.strategy_engine import StrategyAlert
from backend.telemetry.models import (
    FlagState,
    RadioPriority,
    RawConditionsData,
    SessionConditions,
    StartProcedureState,
    SurfaceName,
    TelemetryFrame,
    WeatherConditionsState,
)

_SESSION_TYPE_MAP = {0: "practice", 1: "qualify", 2: "race", 3: "warmup"}
_SESSION_PHASE_MAP = {
    1: "garage",
    2: "gridwalk",
    3: "formation",
    4: "countdown",
    5: "green",
    6: "checkered",
}
_LENGTH_FMT_MAP = {0: "time", 1: "laps", 2: "time_and_laps"}
_GAME_MODE_MAP = {
    0: "Track Test",
    1: "Leaderboard Challenge",
    2: "Competition",
    3: "Single Race",
    4: "Championship",
    5: "Multiplayer",
    6: "Ranked Multiplayer",
    7: "Try Before You Buy",
}
_START_MODE_MAP = {0: "standing", 1: "rolling", 2: "formation"}
_PIT_WINDOW_MAP = {
    0: "disabled",
    1: "closed",
    2: "open",
    3: "stopped",
    4: "completed",
}
_PIT_STATE_MAP = {
    0: "none",
    1: "requested",
    2: "entering",
    3: "stopped",
    4: "exiting",
}
_BW_REASON_MAP = {
    1: "Blue flag 1st warning",
    2: "Blue flag 2nd warning",
    3: "Wrong way",
    4: "Cutting track",
}
_MTRL_MAP: dict[int, SurfaceName] = {
    -1: "unknown",
    0: "none",
    1: "tarmac",
    2: "grass",
    3: "dirt",
    4: "gravel",
    5: "rumble",
    6: "concrete",
}
_HEADLIGHTS_MAP = {0: "off", 1: "on", 2: "strobing"}
_LAP_VALID_MAP = {0: "valid", 1: "this_invalid", 2: "this_and_next_invalid"}
_PIT_ACTION_FLAGS = [
    (2, "Penalty"),
    (4, "Driver Change"),
    (8, "Refuel"),
    (16, "Front Tires"),
    (32, "Rear Tires"),
    (64, "Body Repair"),
    (128, "Front Wing"),
    (256, "Rear Wing"),
    (512, "Suspension"),
]


class ConditionsEngine:
    """Tracks honest weather/surface proxies, flags, pit rules, penalties, damage, and start procedure."""

    def __init__(self) -> None:
        self._vision_lighting: str = "unknown"
        self._vision_visibility: str = "unknown"
        self._vision_surface_cue: str | None = None
        self._vision_summary: str | None = None
        self._vision_updated_at: float | None = None

        self._last_pit_window: str = "unavailable"
        self._last_penalty: str | None = None
        self._last_flatspots: list[bool] = [False, False, False, False]
        self._last_max_damage: float = 0.0

    def reset(self) -> None:
        self._vision_lighting = "unknown"
        self._vision_visibility = "unknown"
        self._vision_surface_cue = None
        self._vision_summary = None
        self._vision_updated_at = None
        self._last_pit_window = "unavailable"
        self._last_penalty = None
        self._last_flatspots = [False, False, False, False]
        self._last_max_damage = 0.0

    def apply_visual_conditions(
        self,
        lighting: str,
        visibility: str,
        surface_cue: str | None,
        summary: str | None,
        timestamp: float,
    ) -> None:
        valid_light = {"bright_day", "overcast", "low_sun", "dim", "unknown"}
        valid_vis = {"clear", "glare", "hazy", "unknown"}
        self._vision_lighting = lighting if lighting in valid_light else "unknown"
        self._vision_visibility = visibility if visibility in valid_vis else "unknown"
        self._vision_surface_cue = surface_cue
        self._vision_summary = summary
        self._vision_updated_at = timestamp

    def update(
        self,
        frame: TelemetryFrame,
        raw_conditions: RawConditionsData | None,
        avg_lap_time_s: float | None = None,
    ) -> tuple[SessionConditions, list[StrategyAlert]]:
        alerts: list[StrategyAlert] = []
        rc = raw_conditions

        # Thermal proxy summary from genuine R3E tire & brake temps
        temps = frame.tire_temp_center.as_list()
        hot_vals = frame.tire_temp_hot.as_list()
        cold_vals = frame.tire_temp_cold.as_list()
        avg_t = sum(temps) / 4.0
        if any(t >= h - 4.0 for t, h in zip(temps, hot_vals)):
            thermal_summary = f"Tires running hot (avg {avg_t:.0f}°C, approaching peak)"
        elif any(t <= c + 2.0 for t, c in zip(temps, cold_vals)):
            thermal_summary = f"Tires cold (avg {avg_t:.0f}°C, build temperature)"
        else:
            thermal_summary = f"Tires in optimal thermal window (avg {avg_t:.0f}°C)"

        has_vision = self._vision_updated_at is not None and (
            self._vision_lighting != "unknown" or self._vision_visibility != "unknown" or self._vision_summary is not None
        )
        weather = WeatherConditionsState(
            telemetry_weather_available=False,  # R3E v3.6 has zero native weather channels
            air_temp_c=None,
            track_temp_c=None,
            rain_intensity=None,
            wind_kph=None,
            thermal_proxy_summary=thermal_summary,
            vision_lighting=self._vision_lighting,  # type: ignore[arg-type]
            vision_visibility=self._vision_visibility,  # type: ignore[arg-type]
            vision_surface_cue=self._vision_surface_cue,
            vision_summary=self._vision_summary,
            vision_updated_at=self._vision_updated_at,
            provenance="telemetry_plus_vision" if has_vision else "telemetry_only",
        )

        # Surface, grip, flatspots
        mtrl_raw = rc.tire_on_mtrl if rc else frame.tire_on_mtrl
        wheel_keys = ("fl", "fr", "rl", "rr")
        wheel_surface: dict[str, SurfaceName] = {
            k: _MTRL_MAP.get(mtrl_raw[i] if i < len(mtrl_raw) else -1, "unknown")
            for i, k in enumerate(wheel_keys)
        }
        off_track_wheels = sum(1 for surf in wheel_surface.values() if surf in ("grass", "dirt", "gravel"))

        flat_raw = rc.tire_flatspot if rc else frame.tire_flatspot
        tire_flatspot = {k: bool(flat_raw[i] if i < len(flat_raw) else False) for i, k in enumerate(wheel_keys)}
        for i, k in enumerate(wheel_keys):
            if tire_flatspot[k] and not self._last_flatspots[i]:
                alerts.append(
                    StrategyAlert(
                        key=f"flatspot_{k}",
                        priority=RadioPriority.TACTICAL,
                        message=f"Flatspot detected on {k.upper()} tire, watch for vibration under braking.",
                    )
                )
        self._last_flatspots = [tire_flatspot[k] for k in wheel_keys]

        if off_track_wheels >= 2 and frame.car_speed_kph > 30.0:
            alerts.append(
                StrategyAlert(
                    key="off_track_surface",
                    priority=RadioPriority.TACTICAL,
                    message=f"{off_track_wheels} wheels off-track, watch dirt on tires for the next corner.",
                )
            )

        # Normalized damage (R3E raw 1.0 = healthy, 0.0 = destroyed, -1.0 = N/A -> invert to 0% = healthy, 100% = destroyed)
        def _dmg_pct(raw_val: float | None) -> float | None:
            if raw_val is None or raw_val < 0.0:
                return None
            return max(0.0, min(100.0, (1.0 - raw_val) * 100.0))

        damage_pct = {
            "engine": _dmg_pct(rc.damage_engine if rc else None),
            "transmission": _dmg_pct(rc.damage_transmission if rc else None),
            "aerodynamics": _dmg_pct(rc.damage_aerodynamics if rc else None),
            "suspension": _dmg_pct(rc.damage_suspension if rc else None),
        }
        max_dmg = max((v for v in damage_pct.values() if v is not None), default=0.0)
        if max_dmg < self._last_max_damage - 2.0:
            self._last_max_damage = max_dmg
        elif max_dmg >= 10.0 and max_dmg - self._last_max_damage >= 5.0:
            self._last_max_damage = max_dmg
            alerts.append(
                StrategyAlert(
                    key="car_damage",
                    priority=RadioPriority.CRITICAL,
                    message=f"Car damage detected, peak damage at {max_dmg:.0f} percent.",
                )
            )

        # Flags
        if rc is not None:
            flags = FlagState(
                green=bool(rc.flag_green == 1),
                yellow=bool(rc.flag_yellow == 1),
                yellow_caused_it=bool(rc.flag_yellow_caused_it == 1),
                yellow_overtake_allowed=bool(rc.flag_yellow_overtake == 1),
                yellow_positions_gained=max(0, rc.flag_yellow_positions_gained),
                sector_yellows=[bool(s == 1) for s in rc.sector_yellow[:3]],
                closest_yellow_dist_m=(
                    rc.closest_yellow_distance_into_track if rc.closest_yellow_distance_into_track >= 0.0 else None
                ),
                blue=bool(rc.flag_blue == 1),
                white=bool(rc.flag_white == 1),
                black=bool(rc.flag_black == 1),
                black_and_white=max(0, rc.flag_black_and_white),
                black_and_white_reason=_BW_REASON_MAP.get(rc.flag_black_and_white),
                checkered=bool(rc.flag_checkered == 1),
            )
        else:
            flags = FlagState(yellow=frame.yellow_flag, blue=frame.blue_flag, green=not frame.yellow_flag)

        if flags.yellow:
            sec_idx = next((i + 1 for i, y in enumerate(flags.sector_yellows) if y), None)
            dist_txt = f" in {flags.closest_yellow_dist_m:.0f}m" if flags.closest_yellow_dist_m else ""
            sec_txt = f"Sector {sec_idx}" if sec_idx else "Track"
            alerts.append(
                StrategyAlert(
                    key="cond_yellow_flag",
                    priority=RadioPriority.CRITICAL,
                    message=f"Yellow flag {sec_txt}{dist_txt}, no overtaking.",
                )
            )
        if flags.blue:
            alerts.append(
                StrategyAlert(
                    key="cond_blue_flag",
                    priority=RadioPriority.TACTICAL,
                    message="Blue flag, faster car behind — let them by safely.",
                )
            )
        if flags.black:
            alerts.append(
                StrategyAlert(
                    key="cond_black_flag",
                    priority=RadioPriority.CRITICAL,
                    message="Black flag shown, check race control immediately.",
                )
            )

        # Pit & session rules
        pit_win = _PIT_WINDOW_MAP.get(rc.pit_window_status if rc else frame.pit_window_status, "unavailable")
        if pit_win == "open" and self._last_pit_window != "open":
            alerts.append(
                StrategyAlert(
                    key="pit_window_open",
                    priority=RadioPriority.TACTICAL,
                    message="Pit window is now open.",
                )
            )
        self._last_pit_window = pit_win

        active_penalties: list[str] = []
        if rc is not None:
            for k, v in rc.penalties.items():
                if v >= 0.0:
                    active_penalties.append(k.replace("_", " ").title())
        active_penalty = active_penalties[0] if active_penalties else None
        if active_penalty and active_penalty != self._last_penalty:
            alerts.append(
                StrategyAlert(
                    key="active_penalty",
                    priority=RadioPriority.CRITICAL,
                    message=f"Penalty active: {active_penalty}.",
                )
            )
        self._last_penalty = active_penalty

        # Laps remaining (lap-based or estimated from time_remaining / avg_lap_time_s)
        laps_total = rc.number_of_laps if (rc and rc.number_of_laps > 0) else (frame.number_of_laps if frame.number_of_laps > 0 else None)
        laps_rem = max(0, laps_total - frame.completed_laps) if laps_total is not None else None
        time_rem = rc.session_time_remaining if (rc and rc.session_time_remaining >= 0.0) else (
            frame.session_time_remaining if frame.session_time_remaining >= 0.0 else None
        )
        est_laps_rem: float | None = float(laps_rem) if laps_rem is not None else None
        if est_laps_rem is None and time_rem is not None:
            ref_lap = avg_lap_time_s if (avg_lap_time_s and avg_lap_time_s > 20.0) else (
                frame.lap_time_best if frame.lap_time_best > 20.0 else 95.0
            )
            extra = 1.0 if (rc and rc.session_length_format == 2) else 0.0
            est_laps_rem = (time_rem / ref_lap) + extra

        # DRS endless guard (INT32_MAX in R3E)
        drs_left = None
        drs_unlimited = False
        if rc and rc.drs_num_activations_left >= 0:
            if rc.drs_num_activations_left >= 1_000_000:
                drs_unlimited = True
            else:
                drs_left = rc.drs_num_activations_left

        pit_actions: list[str] = []
        if rc and rc.pit_action > 0:
            pit_actions = [label for bit, label in _PIT_ACTION_FLAGS if rc.pit_action & bit]

        start_proc = StartProcedureState()
        if rc is not None:
            side_map = {0: "left", 1: "right"}
            pen_map = {0: "none", 1: "jumped_start", 2: "wrong_side"}
            start_proc = StartProcedureState(
                formation_speed_limit_kph=rc.formation_speed_limit * 3.6 if rc.formation_speed_limit >= 0.0 else None,
                formation_pace_floor_kph=rc.formation_pace_floor * 3.6 if rc.formation_pace_floor >= 0.0 else None,
                start_corridor_lap_distance_m=rc.start_corridor_lap_distance if rc.start_corridor_lap_distance >= 0.0 else None,
                formation_side=side_map.get(rc.formation_side, "unavailable"),  # type: ignore[arg-type]
                formation_follow_slot_id=rc.formation_follow_slot_id if rc.formation_follow_slot_id >= 0 else None,
                pitlane_start_delay_remaining_s=(
                    rc.pitlane_start_delay_remaining if rc.pitlane_start_delay_remaining >= 0.0 else None
                ),
                start_penalty_pending=pen_map.get(rc.start_penalty_pending, "unavailable"),  # type: ignore[arg-type]
            )

        conditions = SessionConditions(
            session_type=_SESSION_TYPE_MAP.get(rc.session_type if rc else frame.session_type, "unknown"),  # type: ignore[arg-type]
            session_phase=_SESSION_PHASE_MAP.get(rc.session_phase if rc else frame.session_phase, "unknown"),  # type: ignore[arg-type]
            session_length_format=_LENGTH_FMT_MAP.get(rc.session_length_format if rc else -1, "unknown"),  # type: ignore[arg-type]
            game_mode=_GAME_MODE_MAP.get(rc.game_mode if rc else -1, "unknown"),
            session_time_duration_s=rc.session_time_duration if (rc and rc.session_time_duration >= 0.0) else None,
            session_time_remaining_s=time_rem,
            laps_total=laps_total,
            laps_remaining=laps_rem,
            estimated_laps_remaining=est_laps_rem,
            start_lights=rc.start_lights if (rc and rc.start_lights >= 0) else None,
            start_mode=_START_MODE_MAP.get(rc.start_mode if rc else -1, "unknown"),
            flags=flags,
            pit_window_status=pit_win,  # type: ignore[arg-type]
            pit_window_start=rc.pit_window_start if (rc and rc.pit_window_start >= 0) else None,
            pit_window_end=rc.pit_window_end if (rc and rc.pit_window_end >= 0) else None,
            pit_speed_limit_kph=rc.session_pit_speed_limit_mps * 3.6 if (rc and rc.session_pit_speed_limit_mps > 0) else None,
            pit_limiter_active=bool(rc.pit_limiter == 1) if rc else frame.pit_limiter,
            pit_state=_PIT_STATE_MAP.get(rc.pit_state if rc else -1, "none"),
            pit_actions=pit_actions,
            pit_min_duration_left_s=rc.pit_min_duration_left if (rc and rc.pit_min_duration_left >= 0.0) else None,
            num_pitstops=rc.num_pitstops if (rc and rc.num_pitstops >= 0) else 0,
            fuel_multiplier=rc.fuel_use_active if (rc and rc.fuel_use_active >= 0) else None,
            tire_wear_multiplier=rc.tire_wear_active if (rc and rc.tire_wear_active >= 0) else None,
            cut_track_warnings=rc.cut_track_warnings if (rc and rc.cut_track_warnings >= 0) else 0,
            incident_points=rc.incident_points if (rc and rc.incident_points >= 0) else None,
            max_incident_points=rc.max_incident_points if (rc and rc.max_incident_points >= 0) else None,
            lap_valid_state=_LAP_VALID_MAP.get(rc.lap_valid_state if rc else frame.lap_valid_state, "unknown"),  # type: ignore[arg-type]
            active_penalties=active_penalties,
            active_penalty=active_penalty,
            drs_available=bool(rc.drs_available == 1) if rc else False,
            drs_engaged=bool(rc.drs_engaged == 1) if rc else False,
            drs_activations_left=drs_left,
            drs_unlimited=drs_unlimited,
            ptp_available=bool(rc.ptp_available >= 1) if rc else False,
            ptp_active=bool(rc.ptp_engaged == 1) if rc else False,
            ptp_activations_left=rc.ptp_amount_left if (rc and rc.ptp_amount_left >= 0) else None,
            brake_water_left_l=rc.water_left if (rc and rc.water_left >= 0.0) else None,
            player_tire_compound_front=decode_tire_compound(rc.tire_type_front, rc.tire_subtype_front) if rc else "Unknown",
            player_tire_compound_rear=decode_tire_compound(rc.tire_type_rear, rc.tire_subtype_rear) if rc else "Unknown",
            tire_grip=rc.tire_grip if rc else frame.tire_grip,
            tire_dirt=rc.tire_dirt if rc else frame.tire_dirt,
            tire_flatspot=tire_flatspot,
            wheel_surface=wheel_surface,
            off_track_wheels=off_track_wheels,
            damage_pct=damage_pct,
            headlights=_HEADLIGHTS_MAP.get(rc.headlights if rc else frame.headlights, "unavailable"),  # type: ignore[arg-type]
            start_procedure=start_proc,
            weather=weather,
        )
        return conditions, alerts
