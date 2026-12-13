from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from backend.telemetry.models import (
    RadioPriority,
    StrategyMode,
    StrategyState,
    TelemetryFrame,
    WheelArray,
)


@dataclass
class StrategyAlert:
    key: str
    priority: RadioPriority
    message: str


class StrategyEngine:
    """
    Deterministic stint strategy engine:
    - Rolling fuel burn, laps remaining on fuel, and fuel-save targets
    - Per-wheel tire wear rate & thermal window monitoring (cold / optimal / hot)
    - Opponent gap closing/opening trends -> PUSH / MANAGE / CONSERVE / BOX advisor
    """

    def __init__(self) -> None:
        self._fuel_history: deque[float] = deque(maxlen=5)
        self._wear_history: deque[WheelArray] = deque(maxlen=5)
        self._gap_front_history: deque[float] = deque(maxlen=5)
        self._gap_behind_history: deque[float] = deque(maxlen=5)
        self._last_lap_seen: int = 1
        self._lap_start_fuel: float | None = None
        self._lap_start_wear: WheelArray | None = None
        self.state = StrategyState()

    def update(
        self, frame: TelemetryFrame, estimated_laps_remaining: float | None = None
    ) -> tuple[StrategyState, list[StrategyAlert]]:
        alerts: list[StrategyAlert] = []

        if self._lap_start_fuel is None:
            self._lap_start_fuel = frame.fuel_left
            self._lap_start_wear = frame.tire_wear
            self._last_lap_seen = frame.lap_number

        # Detect lap rollover to update per-lap consumption & degradation rates
        if frame.lap_number > self._last_lap_seen:
            fuel_used = max(0.0, self._lap_start_fuel - frame.fuel_left)
            if 0.2 <= fuel_used <= 15.0:
                self._fuel_history.append(fuel_used)

            if self._lap_start_wear is not None and frame.tire_wear_available:
                wear_delta = WheelArray(
                    fl=max(0.0, (self._lap_start_wear.fl - frame.tire_wear.fl) * 100.0),
                    fr=max(0.0, (self._lap_start_wear.fr - frame.tire_wear.fr) * 100.0),
                    rl=max(0.0, (self._lap_start_wear.rl - frame.tire_wear.rl) * 100.0),
                    rr=max(0.0, (self._lap_start_wear.rr - frame.tire_wear.rr) * 100.0),
                )
                self._wear_history.append(wear_delta)

            if frame.time_delta_front > 0:
                self._gap_front_history.append(frame.time_delta_front)
            if frame.time_delta_behind > 0:
                self._gap_behind_history.append(frame.time_delta_behind)

            self._lap_start_fuel = frame.fuel_left
            self._lap_start_wear = frame.tire_wear
            self._last_lap_seen = frame.lap_number

        fuel_per_lap = (
            sum(self._fuel_history) / len(self._fuel_history)
            if self._fuel_history
            else max(0.5, frame.fuel_per_lap)
        )
        laps_on_fuel = (frame.fuel_left / max(0.25, fuel_per_lap)) if frame.fuel_available else 999.0

        # Fuel save target if race has known remaining laps (lap-based or time-based estimate)
        fuel_save_target = 0.0
        fuel_shortfall_severe = False
        laps_to_finish: float | None = None
        if frame.fuel_available:
            if frame.number_of_laps > 0:
                laps_to_finish = float(max(0, frame.number_of_laps - frame.completed_laps))
            elif estimated_laps_remaining is not None and estimated_laps_remaining > 0:
                laps_to_finish = estimated_laps_remaining

            if laps_to_finish is not None and laps_to_finish > 0 and laps_on_fuel < laps_to_finish:
                target_per_lap = frame.fuel_left / laps_to_finish
                diff = fuel_per_lap - target_per_lap
                if 0.05 < diff <= 0.45:
                    fuel_save_target = diff
                elif diff > 0.45:
                    fuel_save_target = 0.45
                    fuel_shortfall_severe = True

        # Tire thermal status vs R3E compound windows
        temps = {
            "fl": (frame.tire_temp_center.fl, frame.tire_temp_cold.fl, frame.tire_temp_optimal.fl, frame.tire_temp_hot.fl),
            "fr": (frame.tire_temp_center.fr, frame.tire_temp_cold.fr, frame.tire_temp_optimal.fr, frame.tire_temp_hot.fr),
            "rl": (frame.tire_temp_center.rl, frame.tire_temp_cold.rl, frame.tire_temp_optimal.rl, frame.tire_temp_hot.rl),
            "rr": (frame.tire_temp_center.rr, frame.tire_temp_cold.rr, frame.tire_temp_optimal.rr, frame.tire_temp_hot.rr),
        }
        temp_status: dict[str, str] = {}
        hot_wheels: list[str] = []
        cold_wheels: list[str] = []
        for wheel, (curr, cold, opt, hot) in temps.items():
            # Warn slightly before hitting R3E hot_temp threshold
            if curr >= hot - 4.0:
                temp_status[wheel] = "hot"
                hot_wheels.append(wheel.upper())
            elif curr <= cold + 2.0:
                temp_status[wheel] = "cold"
                cold_wheels.append(wheel.upper())
            else:
                temp_status[wheel] = "optimal"

        deg_per_lap = WheelArray()
        if self._wear_history:
            n = len(self._wear_history)
            deg_per_lap = WheelArray(
                fl=sum(w.fl for w in self._wear_history) / n,
                fr=sum(w.fr for w in self._wear_history) / n,
                rl=sum(w.rl for w in self._wear_history) / n,
                rr=sum(w.rr for w in self._wear_history) / n,
            )

        wear_pct = WheelArray(
            fl=frame.tire_wear.fl * 100.0,
            fr=frame.tire_wear.fr * 100.0,
            rl=frame.tire_wear.rl * 100.0,
            rr=frame.tire_wear.rr * 100.0,
        )
        min_wear = min(wear_pct.as_list()) if frame.tire_wear_available else 100.0

        gap_front = frame.time_delta_front if frame.time_delta_front > 0 else None
        gap_behind = frame.time_delta_behind if frame.time_delta_behind > 0 else None
        front_trend = (
            (self._gap_front_history[-1] - self._gap_front_history[0]) / max(1, len(self._gap_front_history) - 1)
            if len(self._gap_front_history) >= 2
            else None
        )
        behind_trend = (
            (self._gap_behind_history[-1] - self._gap_behind_history[0]) / max(1, len(self._gap_behind_history) - 1)
            if len(self._gap_behind_history) >= 2
            else None
        )

        # Decide tactical StrategyMode
        mode = StrategyMode.MANAGE
        reasons: list[str] = []
        headline = "Maintain steady rhythm; tires and fuel nominal"

        if frame.fuel_available and laps_on_fuel <= 1.35 and not frame.in_pitlane:
            mode = StrategyMode.BOX
            headline = f"Box this lap — {laps_on_fuel:.1f} laps of fuel remaining"
            reasons.append(f"Fuel critically low ({frame.fuel_left:.1f}L left, {fuel_per_lap:.2f}L/lap)")
            alerts.append(
                StrategyAlert(
                    key="box_fuel_critical",
                    priority=RadioPriority.CRITICAL,
                    message=f"Box this lap for fuel, only {laps_on_fuel:.1f} laps remaining.",
                )
            )
        elif min_wear < 22.0 and not frame.in_pitlane:
            mode = StrategyMode.BOX
            headline = f"Box soon — minimum tire life at {min_wear:.0f}%"
            reasons.append(f"Severe tire wear ({min_wear:.0f}% remaining)")
            alerts.append(
                StrategyAlert(
                    key="box_tire_wear",
                    priority=RadioPriority.CRITICAL,
                    message=f"Tire life critical at {min_wear:.0f} percent. Plan to box.",
                )
            )
        elif hot_wheels or fuel_save_target > 0.12:
            mode = StrategyMode.CONSERVE
            if hot_wheels:
                reasons.append(f"Tires overheating: {', '.join(hot_wheels)}")
                alerts.append(
                    StrategyAlert(
                        key="conserve_tire_hot",
                        priority=RadioPriority.TACTICAL,
                        message=f"Conserve {', '.join(hot_wheels)} tires, temps approaching peak window.",
                    )
                )
            if fuel_shortfall_severe:
                reasons.append(f"Fuel short to finish (need +{fuel_save_target:.2f} L/lap save or pit)")
                alerts.append(
                    StrategyAlert(
                        key="conserve_fuel",
                        priority=RadioPriority.TACTICAL,
                        message="Fuel short to finish, lift and coast or plan a pit stop.",
                    )
                )
            elif fuel_save_target > 0.12:
                reasons.append(f"Lift and coast to save {fuel_save_target:.2f} L/lap")
                alerts.append(
                    StrategyAlert(
                        key="conserve_fuel",
                        priority=RadioPriority.TACTICAL,
                        message=f"Lift and coast slightly, target saving {fuel_save_target:.2f} liters per lap.",
                    )
                )
            headline = "Conserve — " + "; ".join(reasons)
        elif (
            gap_front is not None
            and gap_front < 2.5
            and (front_trend is None or front_trend < -0.1)
            and not hot_wheels
            and laps_on_fuel > 2.5
        ):
            mode = StrategyMode.PUSH
            reasons.append(f"Car ahead +{gap_front:.1f}s and closing")
            reasons.append("Tire thermal headroom available")
            headline = f"Push now — closing on P{max(1, frame.position - 1)} (+{gap_front:.1f}s)"
            alerts.append(
                StrategyAlert(
                    key="push_closing_front",
                    priority=RadioPriority.TACTICAL,
                    message=f"Tires are in the window. Push now, gap ahead is {gap_front:.1f} seconds.",
                )
            )
        elif gap_behind is not None and gap_behind < 1.2 and (behind_trend is not None and behind_trend < -0.15):
            mode = StrategyMode.PUSH
            reasons.append(f"Car behind -{gap_behind:.1f}s and closing fast")
            headline = f"Push / Defend — car behind at {gap_behind:.1f}s"
            alerts.append(
                StrategyAlert(
                    key="push_defend",
                    priority=RadioPriority.TACTICAL,
                    message=f"Car behind closing at {gap_behind:.1f} seconds, pick up pace on exits.",
                )
            )
        else:
            if cold_wheels:
                reasons.append(f"Build heat in {', '.join(cold_wheels)}")
            reasons.append(f"{laps_on_fuel:.1f} laps of fuel left")

        if frame.yellow_flag:
            alerts.append(
                StrategyAlert(
                    key="yellow_flag",
                    priority=RadioPriority.CRITICAL,
                    message="Yellow flag on track, watch ahead.",
                )
            )

        self.state = StrategyState(
            mode=mode,
            headline=headline,
            reasons=reasons,
            fuel_left_l=frame.fuel_left,
            fuel_per_lap_l=fuel_per_lap,
            laps_remaining_on_fuel=laps_on_fuel,
            fuel_save_target_l_per_lap=fuel_save_target,
            tire_wear_pct=wear_pct,
            tire_deg_pct_per_lap=deg_per_lap,
            tire_temp_status=temp_status,
            gap_front_s=gap_front,
            gap_front_trend_s_per_lap=front_trend,
            gap_behind_s=gap_behind,
            gap_behind_trend_s_per_lap=behind_trend,
        )
        return self.state, alerts
