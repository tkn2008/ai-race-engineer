from __future__ import annotations

import math
from collections import defaultdict, deque

from backend.analysis.strategy_engine import StrategyAlert
from backend.telemetry.models import (
    RadioPriority,
    RawDriverEntry,
    RivalCar,
    RivalsSummary,
    TelemetryFrame,
)

_PITSTOP_STATUS_MAP = {
    0: "two_tyres_unserved",
    1: "four_tyres_unserved",
    2: "served",
}

_FINISH_STATUS_MAP = {
    -1: "unknown",
    0: "racing",
    1: "finished",
    2: "dnf",
    3: "dnq",
    4: "dns",
    5: "dq",
}

_TIRE_SUBTYPE_MAP = {
    0: "Primary",
    1: "Alternate",
    2: "Soft",
    3: "Medium",
    4: "Hard",
}

_TIRE_TYPE_MAP = {
    0: "Option",
    1: "Prime",
}

_PENALTY_TYPE_MAP = {
    0: "Drive-Through",
    1: "Stop-and-Go",
    2: "Pitstop Penalty",
    3: "Time Penalty",
    4: "Slow-Down",
    5: "Disqualified",
}


def decode_tire_compound(tire_type: int, tire_subtype: int) -> str:
    if tire_subtype in _TIRE_SUBTYPE_MAP:
        return _TIRE_SUBTYPE_MAP[tire_subtype]
    if tire_type in _TIRE_TYPE_MAP:
        return _TIRE_TYPE_MAP[tire_type]
    return "Unknown"


def decode_cumulative_sectors(raw: list[float]) -> tuple[list[float | None], float | None]:
    """Decode R3E cumulative sector splits [S1, S1+S2, S1+S2+S3] into individual sectors + lap."""
    if len(raw) < 3:
        return [None, None, None], None
    c1, c2, c3 = raw[0], raw[1], raw[2]
    s1 = c1 if c1 > 0.0 else None
    s2 = (c2 - c1) if (c1 > 0.0 and c2 > c1) else None
    s3 = (c3 - c2) if (c2 > 0.0 and c3 > c2) else None
    lap = c3 if c3 > 0.0 else None
    return [s1, s2, s3], lap


def decode_penalty_label(entry: RawDriverEntry) -> tuple[bool, str | None]:
    if entry.penalty_type >= 0:
        return True, _PENALTY_TYPE_MAP.get(entry.penalty_type, "Penalty")
    for k, v in entry.penalties.items():
        if v >= 0.0:
            return True, k.replace("_", " ").title()
    return False, None


def wrapped_relative_distance(rival_dist: float, player_dist: float, track_length: float) -> float:
    """Signed wrapped track distance in meters (>0 = rival ahead, <0 = rival behind)."""
    tl = max(100.0, track_length)
    diff = (rival_dist - player_dist) % tl
    if diff > tl * 0.5:
        diff -= tl
    return diff


class RivalTracker:
    """Tracks multi-car grid standings, gaps, closing rates, traffic, and battle alerts."""

    def __init__(self) -> None:
        self._gap_history: dict[int, deque[tuple[int, float]]] = defaultdict(lambda: deque(maxlen=6))
        self._last_pit_state: dict[int, bool] = {}
        self._last_pit_count: dict[int, int] = {}
        self._last_penalty_state: dict[int, bool] = {}
        self._last_recorded_lap_by_slot: dict[int, int] = {}

    def reset(self) -> None:
        self._gap_history.clear()
        self._last_pit_state.clear()
        self._last_pit_count.clear()
        self._last_penalty_state.clear()
        self._last_recorded_lap_by_slot.clear()

    def _find_player_entry(self, frame: TelemetryFrame, entries: list[RawDriverEntry]) -> RawDriverEntry | None:
        if frame.player_slot_id >= 0:
            for e in entries:
                if e.slot_id == frame.player_slot_id:
                    return e
        if frame.player_user_id >= 0:
            for e in entries:
                if e.user_id == frame.player_user_id:
                    return e
        if frame.player_name:
            for e in entries:
                if e.driver_name == frame.player_name and e.place == frame.position:
                    return e
        for e in entries:
            if e.place == frame.position:
                return e
        return None

    def update(
        self, frame: TelemetryFrame, raw_rivals: list[RawDriverEntry]
    ) -> tuple[RivalsSummary, list[StrategyAlert]]:
        alerts: list[StrategyAlert] = []
        if not raw_rivals:
            return (
                RivalsSummary(
                    total_cars=frame.num_cars,
                    player_slot_id=frame.player_slot_id,
                    player_position=frame.position,
                    player_position_class=frame.position_class,
                ),
                alerts,
            )

        # Deduplicate by slot_id and sort by place
        deduped: dict[int, RawDriverEntry] = {}
        for entry in raw_rivals:
            if entry.slot_id >= 0 and entry.place > 0:
                deduped[entry.slot_id] = entry
        ordered = sorted(deduped.values(), key=lambda e: e.place)
        if not ordered:
            return RivalsSummary(total_cars=frame.num_cars), alerts

        player_entry = self._find_player_entry(frame, ordered)
        player_slot = player_entry.slot_id if player_entry else frame.player_slot_id
        player_class = player_entry.class_id if player_entry else frame.player_class_id
        player_pos = player_entry.place if player_entry else frame.position
        player_pos_class = player_entry.place_class if player_entry else frame.position_class
        player_laps = player_entry.completed_laps if player_entry else frame.completed_laps
        player_dist = player_entry.lap_distance if player_entry else frame.lap_distance
        _, player_last_lap = (
            decode_cumulative_sectors(player_entry.sector_time_previous_self)
            if player_entry
            else ([None, None, None], frame.lap_time_previous if frame.lap_time_previous > 0 else None)
        )
        _, player_best_lap = (
            decode_cumulative_sectors(player_entry.sector_time_best_self)
            if player_entry
            else ([None, None, None], frame.lap_time_best if frame.lap_time_best > 0 else None)
        )

        is_race = frame.session_type == 2
        session_gap_mode = "on_track_race" if is_race else "leaderboard_best_lap"

        # Build cumulative race gaps relative to player using chain of time_delta_front/behind
        race_gaps: dict[int, float | None] = {}
        if is_race and player_entry is not None:
            player_idx = next((i for i, e in enumerate(ordered) if e.slot_id == player_slot), None)
            if player_idx is not None:
                race_gaps[player_slot] = 0.0
                # Walk backwards to P1 (cars AHEAD -> negative gap)
                acc = 0.0
                for idx in range(player_idx, 0, -1):
                    curr = ordered[idx]
                    ahead = ordered[idx - 1]
                    step = curr.time_delta_front if curr.time_delta_front >= 0.0 else None
                    if step is None:
                        rel_d = abs(wrapped_relative_distance(ahead.lap_distance, curr.lap_distance, frame.track_length))
                        step = rel_d / max(15.0, curr.car_speed_mps or 35.0)
                    acc -= step
                    race_gaps[ahead.slot_id] = acc
                # Walk forwards to last place (cars BEHIND -> positive gap)
                acc = 0.0
                for idx in range(player_idx, len(ordered) - 1):
                    curr = ordered[idx]
                    behind = ordered[idx + 1]
                    step = curr.time_delta_behind if curr.time_delta_behind >= 0.0 else None
                    if step is None:
                        rel_d = abs(wrapped_relative_distance(curr.lap_distance, behind.lap_distance, frame.track_length))
                        step = rel_d / max(15.0, behind.car_speed_mps or 35.0)
                    acc += step
                    race_gaps[behind.slot_id] = acc

        leader_gap_base = race_gaps.get(ordered[0].slot_id) if is_race else None
        if frame.in_pitlane:
            self._gap_history.clear()

        rivals: list[RivalCar] = []
        for entry in ordered:
            is_player = entry.slot_id == player_slot
            same_class = (entry.class_id == player_class) if (player_class >= 0 and entry.class_id >= 0) else True
            curr_secs, _ = decode_cumulative_sectors(entry.sector_time_current_self)
            _, last_lap = decode_cumulative_sectors(entry.sector_time_previous_self)
            best_secs, best_lap = decode_cumulative_sectors(entry.sector_time_best_self)

            pace_delta = (
                (last_lap - player_last_lap)
                if (last_lap is not None and player_last_lap is not None and not is_player)
                else None
            )

            rel_m = 0.0 if is_player else wrapped_relative_distance(entry.lap_distance, player_dist, frame.track_length)
            dist_3d = (
                0.0
                if is_player
                else math.sqrt((entry.pos_x - frame.pos_x) ** 2 + (entry.pos_z - frame.pos_z) ** 2)
            )

            gap_mode = session_gap_mode
            if is_player:
                gap_to_player: float | None = 0.0
            elif is_race:
                gap_to_player = race_gaps.get(entry.slot_id)
            else:
                if best_lap is not None and player_best_lap is not None:
                    gap_to_player = best_lap - player_best_lap
                else:
                    gap_mode = "distance_estimate"
                    gap_to_player = -rel_m / max(15.0, frame.car_speed_mps or 35.0)

            gap_to_leader: float | None = None
            if is_race and leader_gap_base is not None and gap_to_player is not None:
                gap_to_leader = gap_to_player - leader_gap_base
            elif not is_race and best_lap is not None:
                leader_best = decode_cumulative_sectors(ordered[0].sector_time_best_self)[1]
                if leader_best is not None:
                    gap_to_leader = best_lap - leader_best

            # Closing rate (positive = gap shrinking); clear history on pit stops to avoid pit-spike distortion
            in_pit = bool(entry.in_pitlane == 1)
            prev_pits = self._last_pit_count.get(entry.slot_id, entry.num_pitstops)
            pitted_recently = entry.num_pitstops > prev_pits
            self._last_pit_count[entry.slot_id] = entry.num_pitstops

            closing_rate: float | None = None
            gap_trend: str = "unknown"
            est_laps: float | None = None

            if not is_player:
                if in_pit or frame.in_pitlane or pitted_recently:
                    self._gap_history[entry.slot_id].clear()
                elif gap_to_player is not None:
                    hist = self._gap_history[entry.slot_id]
                    last_rec = self._last_recorded_lap_by_slot.get(entry.slot_id, -1)
                    if frame.lap_number > last_rec or not hist:
                        hist.append((frame.lap_number, abs(gap_to_player)))
                        self._last_recorded_lap_by_slot[entry.slot_id] = frame.lap_number
                    if len(hist) >= 2:
                        lap_span = max(1, hist[-1][0] - hist[0][0])
                        closing_rate = (hist[0][1] - hist[-1][1]) / lap_span
                        if closing_rate > 0.08:
                            gap_trend = "closing"
                            if abs(gap_to_player) > 0.2:
                                est_laps = abs(gap_to_player) / closing_rate
                        elif closing_rate < -0.08:
                            gap_trend = "opening"
                        else:
                            gap_trend = "steady"

            # Continuous progress lapped relation (prevents S/F line flicker when cars are 10m apart)
            rival_prog = entry.completed_laps + entry.lap_distance_fraction
            player_prog = player_laps + frame.lap_distance_fraction
            prog_diff = rival_prog - player_prog
            if prog_diff >= 0.75:
                lapped_rel = "lapping_player"
            elif prog_diff <= -0.75:
                lapped_rel = "lapped_by_player"
            else:
                lapped_rel = "same_lap"

            has_pen, pen_label = decode_penalty_label(entry)
            rival_obj = RivalCar(
                slot_id=entry.slot_id,
                user_id=entry.user_id,
                driver_name=entry.driver_name,
                car_number=entry.car_number,
                class_id=entry.class_id,
                model_id=entry.model_id,
                position=entry.place,
                position_class=entry.place_class if entry.place_class > 0 else entry.place,
                is_player=is_player,
                same_class=same_class,
                completed_laps=entry.completed_laps,
                lap_distance_m=entry.lap_distance,
                lap_distance_fraction=entry.lap_distance_fraction,
                track_sector=max(1, entry.track_sector),
                pos_x=entry.pos_x,
                pos_z=entry.pos_z,
                speed_kph=entry.car_speed_mps * 3.6,
                current_lap_valid=bool(entry.current_lap_valid == 1),
                gap_to_player_s=gap_to_player,
                gap_to_leader_s=gap_to_leader,
                gap_mode=gap_mode,  # type: ignore[arg-type]
                closing_rate_s_per_lap=closing_rate,
                gap_trend=gap_trend,  # type: ignore[arg-type]
                est_laps_to_catch=est_laps,
                relative_distance_m=rel_m,
                distance_3d_m=dist_3d,
                last_lap_s=last_lap,
                best_lap_s=best_lap,
                current_sector_times_s=curr_secs,
                best_sector_times_s=best_secs,
                pace_delta_vs_player_s=pace_delta,
                tire_compound_front=decode_tire_compound(entry.tire_type_front, entry.tire_subtype_front),
                tire_compound_rear=decode_tire_compound(entry.tire_type_rear, entry.tire_subtype_rear),
                in_pitlane=in_pit,
                num_pitstops=entry.num_pitstops,
                pitstop_status=_PITSTOP_STATUS_MAP.get(entry.pitstop_status, "unavailable"),  # type: ignore[arg-type]
                has_penalty=has_pen,
                penalty_label=pen_label,
                drs_active=bool(entry.drs_state == 1),
                ptp_active=bool(entry.ptp_state == 1),
                virtual_energy=entry.virtual_energy if entry.virtual_energy >= 0.0 else None,
                finish_status=_FINISH_STATUS_MAP.get(entry.finish_status, "racing"),
                lapped_relation=lapped_rel,  # type: ignore[arg-type]
                rating=entry.rating if entry.rating >= 0.0 else None,
                reputation=entry.reputation if entry.reputation >= 0.0 else None,
            )
            rivals.append(rival_obj)

            if not is_player:
                prev_pit = self._last_pit_state.get(entry.slot_id, False)
                if in_pit and not prev_pit and abs(entry.place - player_pos) <= 2:
                    alerts.append(
                        StrategyAlert(
                            key=f"rival_pit_{entry.slot_id}",
                            priority=RadioPriority.TACTICAL,
                            message=f"P{entry.place} {entry.driver_name} just entered the pit lane.",
                        )
                    )
                self._last_pit_state[entry.slot_id] = in_pit

                prev_pen = self._last_penalty_state.get(entry.slot_id, False)
                if has_pen and not prev_pen and abs(entry.place - player_pos) <= 2:
                    alerts.append(
                        StrategyAlert(
                            key=f"rival_pen_{entry.slot_id}",
                            priority=RadioPriority.TACTICAL,
                            message=f"P{entry.place} {entry.driver_name} has a {pen_label or 'penalty'}.",
                        )
                    )
                self._last_penalty_state[entry.slot_id] = has_pen

        leader_overall = rivals[0]
        same_class_rivals = [r for r in rivals if r.same_class]
        leader_class = same_class_rivals[0] if same_class_rivals else None
        car_ahead = next((r for r in reversed(rivals) if r.position < player_pos), None)
        car_behind = next((r for r in rivals if r.position > player_pos), None)
        class_ahead = next((r for r in reversed(same_class_rivals) if r.position_class < player_pos_class), None)
        class_behind = next((r for r in same_class_rivals if r.position_class > player_pos_class), None)

        nearby_traffic = sorted(
            [r for r in rivals if not r.is_player and abs(r.relative_distance_m) <= 150.0],
            key=lambda r: abs(r.relative_distance_m),
        )
        relative_cars = sorted(
            [r for r in rivals if not r.is_player],
            key=lambda r: abs(r.relative_distance_m),
        )[:6]

        # Battle status & alerts (only trigger race gap battles during actual Race sessions)
        battle_status = "clear"
        battle_headline: str | None = None

        faster_lapping = [
            r for r in nearby_traffic if r.lapped_relation == "lapping_player" and -120.0 <= r.relative_distance_m <= 0.0
        ]
        side_by_side = [r for r in nearby_traffic if abs(r.relative_distance_m) <= 12.0 and not r.in_pitlane]

        if frame.blue_flag or faster_lapping:
            battle_status = "blue_flag_traffic"
            tgt = faster_lapping[0] if faster_lapping else None
            battle_headline = f"Faster traffic approaching ({tgt.driver_name})" if tgt else "Blue flag traffic"
        elif side_by_side:
            battle_status = "side_by_side"
            battle_headline = f"Side-by-side with {side_by_side[0].driver_name} (P{side_by_side[0].position})"
        elif is_race and car_behind and car_behind.gap_to_player_s is not None and car_behind.gap_to_player_s <= 1.2 and not car_behind.in_pitlane:
            battle_status = "under_pressure"
            battle_headline = f"Under pressure from P{car_behind.position} {car_behind.driver_name} (+{car_behind.gap_to_player_s:.2f}s)"
            if car_behind.gap_trend == "closing":
                alerts.append(
                    StrategyAlert(
                        key=f"rival_pressure_{car_behind.slot_id}",
                        priority=RadioPriority.TACTICAL,
                        message=f"{car_behind.driver_name} is {car_behind.gap_to_player_s:.1f} seconds behind and closing.",
                    )
                )
        elif is_race and car_ahead and car_ahead.gap_to_player_s is not None and abs(car_ahead.gap_to_player_s) <= 1.8 and not car_ahead.in_pitlane:
            battle_status = "hunting"
            battle_headline = f"Hunting P{car_ahead.position} {car_ahead.driver_name} ({car_ahead.gap_to_player_s:.2f}s)"
            if car_ahead.gap_trend == "closing":
                alerts.append(
                    StrategyAlert(
                        key=f"rival_hunt_{car_ahead.slot_id}",
                        priority=RadioPriority.TACTICAL,
                        message=f"Closing on P{car_ahead.position} {car_ahead.driver_name}, gap {abs(car_ahead.gap_to_player_s):.1f} seconds.",
                    )
                )

        player_self = next((r for r in rivals if r.is_player), None)
        gap_to_leader = (
            abs(player_self.gap_to_leader_s) if (player_self and player_self.gap_to_leader_s is not None) else None
        )
        gap_to_class_leader = (
            abs(leader_class.gap_to_player_s) if (leader_class and leader_class.gap_to_player_s is not None) else None
        )

        summary = RivalsSummary(
            total_cars=len(rivals),
            class_cars=max(1, len(same_class_rivals)),
            player_slot_id=player_slot,
            player_position=player_pos,
            player_position_class=player_pos_class,
            session_gap_mode=session_gap_mode,  # type: ignore[arg-type]
            gap_to_leader_s=gap_to_leader,
            gap_to_class_leader_s=gap_to_class_leader,
            leader_overall=leader_overall,
            leader_class=leader_class,
            car_ahead=car_ahead,
            car_behind=car_behind,
            class_ahead=class_ahead,
            class_behind=class_behind,
            battle_status=battle_status,  # type: ignore[arg-type]
            battle_headline=battle_headline,
            nearby_traffic=nearby_traffic,
            relative_cars=relative_cars,
            standings=rivals,
        )
        return summary, alerts
