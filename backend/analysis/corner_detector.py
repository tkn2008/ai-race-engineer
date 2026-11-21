from __future__ import annotations

import numpy as np

from backend.telemetry.models import (
    CornerDefinition,
    CornerMetrics,
    DistanceSample,
    TelemetryFrame,
)


def detect_corners(samples: list[DistanceSample], min_corner_span_m: float = 45.0) -> list[CornerDefinition]:
    """
    Automatically segment a distance-indexed reference lap into numbered corners.
    Uses sustained lateral G / steering input combined with braking entry & exit expansion.
    """
    if len(samples) < 20:
        return []

    dists = np.array([s.dist_m for s in samples], dtype=float)
    lat_g = np.array([s.lat_g for s in samples], dtype=float)
    steer = np.array([s.steer for s in samples], dtype=float)
    speed = np.array([s.speed_kph for s in samples], dtype=float)
    brake = np.array([s.brake for s in samples], dtype=float)
    throttle = np.array([s.throttle for s in samples], dtype=float)

    turning = (np.abs(lat_g) > 0.32) | (np.abs(steer) > 0.14)
    raw_segments: list[tuple[int, int]] = []
    in_seg = False
    start_idx = 0

    for i, flag in enumerate(turning):
        if flag and not in_seg:
            in_seg = True
            start_idx = i
        elif not flag and in_seg:
            in_seg = False
            if dists[i - 1] - dists[start_idx] >= min_corner_span_m:
                raw_segments.append((start_idx, i - 1))
    if in_seg and dists[-1] - dists[start_idx] >= min_corner_span_m:
        raw_segments.append((start_idx, len(samples) - 1))

    # Merge segments separated by < 70m of straight with same turn direction
    merged: list[tuple[int, int]] = []
    for s_idx, e_idx in raw_segments:
        if not merged:
            merged.append((s_idx, e_idx))
            continue
        prev_s, prev_e = merged[-1]
        gap_m = dists[s_idx] - dists[prev_e]
        prev_dir = np.sign(np.mean(steer[prev_s : prev_e + 1]))
        curr_dir = np.sign(np.mean(steer[s_idx : e_idx + 1]))
        if gap_m < 70.0 and prev_dir == curr_dir:
            merged[-1] = (prev_s, e_idx)
        else:
            merged.append((s_idx, e_idx))

    corners: list[CornerDefinition] = []
    for corner_num, (s_idx, e_idx) in enumerate(merged, start=1):
        # Expand backwards to capture braking initiation
        ext_s = s_idx
        while ext_s > 0 and (dists[s_idx] - dists[ext_s]) < 160.0 and brake[ext_s - 1] > 0.10:
            ext_s -= 1

        # Expand forwards to capture throttle application out of corner
        ext_e = e_idx
        while ext_e < len(samples) - 1 and (dists[ext_e] - dists[e_idx]) < 110.0 and throttle[ext_e] < 0.90:
            ext_e += 1

        seg_speeds = speed[ext_s : ext_e + 1]
        apex_rel = int(np.argmin(seg_speeds))
        apex_idx = ext_s + apex_rel
        mean_steer = float(np.mean(steer[s_idx : e_idx + 1]))
        direction = "right" if mean_steer >= 0 else "left"

        corners.append(
            CornerDefinition(
                corner_id=corner_num,
                name=f"T{corner_num}",
                start_m=float(dists[ext_s]),
                apex_m=float(dists[apex_idx]),
                end_m=float(dists[ext_e]),
                direction=direction,
            )
        )
    return corners


def _interp_elapsed(samples: list[DistanceSample], dist_m: float) -> float:
    dists = np.array([s.dist_m for s in samples], dtype=float)
    times = np.array([s.elapsed_s for s in samples], dtype=float)
    return float(np.interp(dist_m, dists, times))


def analyze_corner_metrics(
    lap_number: int,
    raw_frames: list[TelemetryFrame],
    samples: list[DistanceSample],
    corners: list[CornerDefinition],
    ref_samples: list[DistanceSample] | None = None,
    ref_corner_metrics: dict[int, CornerMetrics] | None = None,
) -> list[CornerMetrics]:
    """Compute per-corner braking, apex, throttle, anomaly flags, and Δt vs reference."""
    if not samples or not corners:
        return []

    results: list[CornerMetrics] = []
    for idx_c, c in enumerate(corners):
        prev_end = corners[idx_c - 1].end_m if idx_c > 0 else 0.0
        approach_start = max(prev_end, c.start_m - 60.0)
        gate_start = max(prev_end, c.start_m - 25.0)

        seg_s = [s for s in samples if gate_start <= s.dist_m <= c.end_m]
        if len(seg_s) < 3:
            continue
        approach_s = [s for s in samples if approach_start <= s.dist_m <= c.apex_m]
        seg_raw = [f for f in raw_frames if gate_start <= f.lap_distance <= c.end_m]

        speeds = np.array([s.speed_kph for s in seg_s], dtype=float)
        dists = np.array([s.dist_m for s in seg_s], dtype=float)
        brakes = np.array([s.brake for s in seg_s], dtype=float)
        throttles = np.array([s.throttle for s in seg_s], dtype=float)
        steers = np.array([s.steer for s in seg_s], dtype=float)

        apex_pos = int(np.argmin(speeds))
        min_speed = float(speeds[apex_pos])
        apex_dist = float(dists[apex_pos])

        app_dists = np.array([s.dist_m for s in approach_s], dtype=float)
        app_brakes = np.array([s.brake for s in approach_s], dtype=float)
        brake_indices = np.where(app_brakes > 0.12)[0]
        brake_point_m = float(app_dists[brake_indices[0]]) if len(brake_indices) > 0 else None
        peak_brake_pct = float(max(np.max(brakes), np.max(app_brakes) if len(app_brakes) else 0.0) * 100.0)

        # Trail-braking score: overlap of brake > 0.10 while steering > 0.15 approaching apex
        approaching = np.arange(len(seg_s)) <= apex_pos
        trail_samples = np.sum(approaching & (brakes > 0.10) & (np.abs(steers) > 0.15))
        turn_in_samples = max(1, int(np.sum(approaching & (np.abs(steers) > 0.15))))
        trail_score = float(min(1.0, trail_samples / turn_in_samples))

        # Throttle application past apex
        exit_mask = np.arange(len(seg_s)) >= apex_pos
        thr_on_idx = np.where(exit_mask & (throttles > 0.25))[0]
        thr_full_idx = np.where(exit_mask & (throttles > 0.90))[0]
        throttle_on_m = float(dists[thr_on_idx[0]]) if len(thr_on_idx) > 0 else None
        full_throttle_m = float(dists[thr_full_idx[0]]) if len(thr_full_idx) > 0 else None

        t_start = _interp_elapsed(samples, gate_start)
        t_apex = _interp_elapsed(samples, apex_dist)
        t_end = _interp_elapsed(samples, c.end_m)
        time_in_corner = max(0.0, t_end - t_start)

        entry_delta_s = 0.0
        mid_delta_s = 0.0
        exit_delta_s = 0.0
        total_delta_s = 0.0
        if ref_samples:
            ref_t_start = _interp_elapsed(ref_samples, gate_start)
            ref_t_apex = _interp_elapsed(ref_samples, c.apex_m)
            ref_t_end = _interp_elapsed(ref_samples, c.end_m)
            entry_delta_s = (t_apex - t_start) - (ref_t_apex - ref_t_start)
            exit_delta_s = (t_end - t_apex) - (ref_t_end - ref_t_apex)
            total_delta_s = time_in_corner - (ref_t_end - ref_t_start)
            mid_delta_s = total_delta_s - (entry_delta_s + exit_delta_s)

        brake_diff_m = None
        min_spd_diff = 0.0
        if ref_corner_metrics and c.corner_id in ref_corner_metrics:
            ref_c = ref_corner_metrics[c.corner_id]
            if brake_point_m is not None and ref_c.brake_point_m is not None:
                brake_diff_m = brake_point_m - ref_c.brake_point_m
            min_spd_diff = min_speed - ref_c.min_speed_kph

        # Slip & handling anomaly detection from raw 60 Hz frames
        front_lockup = False
        rear_wheelspin = False
        oversteer_corrections = 0
        if seg_raw:
            lock_hits = 0
            spin_hits = 0
            prev_steer = seg_raw[0].steer_input
            prev_sign = 0
            for f in seg_raw:
                spd = max(3.0, f.car_speed_mps)
                min_front_whl = min(f.tire_speed_mps.fl, f.tire_speed_mps.fr)
                max_rear_whl = max(f.tire_speed_mps.rl, f.tire_speed_mps.rr)
                if f.brake > 0.25 and (f.abs_active or (min_front_whl > 0 and min_front_whl < spd * 0.84)):
                    lock_hits += 1
                if f.throttle > 0.45 and (f.tc_active or max_rear_whl > spd * 1.12):
                    spin_hits += 1
                ds = f.steer_input - prev_steer
                if abs(ds) > 0.08:
                    sign = 1 if ds > 0 else -1
                    if prev_sign != 0 and sign != prev_sign:
                        oversteer_corrections += 1
                    prev_sign = sign
                prev_steer = f.steer_input
            front_lockup = lock_hits >= 2
            rear_wheelspin = spin_hits >= 2

        results.append(
            CornerMetrics(
                corner_id=c.corner_id,
                name=c.name,
                lap_number=lap_number,
                entry_speed_kph=float(speeds[0]),
                min_speed_kph=min_speed,
                exit_speed_kph=float(speeds[-1]),
                brake_point_m=brake_point_m,
                peak_brake_pct=peak_brake_pct,
                trail_brake_score=trail_score,
                throttle_on_m=throttle_on_m,
                full_throttle_m=full_throttle_m,
                time_in_corner_s=time_in_corner,
                delta_vs_best_s=total_delta_s,
                entry_delta_s=entry_delta_s,
                mid_delta_s=mid_delta_s,
                exit_delta_s=exit_delta_s,
                brake_point_diff_m=brake_diff_m,
                min_speed_diff_kph=min_spd_diff,
                front_lockup=front_lockup,
                rear_wheelspin=rear_wheelspin,
                oversteer_corrections=oversteer_corrections,
            )
        )
    return results


def generate_coaching_tips(corners: list[CornerMetrics], top_n: int = 2) -> list[str]:
    """Generate concise driver coaching insights for the highest time-loss corners."""
    if not corners:
        return []
    ranked = sorted(corners, key=lambda c: c.delta_vs_best_s, reverse=True)
    tips: list[str] = []
    for c in ranked[:top_n]:
        if c.delta_vs_best_s <= 0.05 and not c.front_lockup and not c.rear_wheelspin:
            continue
        reasons: list[str] = []
        if c.brake_point_diff_m is not None and c.brake_point_diff_m < -5.0:
            reasons.append(f"braking {abs(c.brake_point_diff_m):.0f}m earlier than PB")
        if c.min_speed_diff_kph < -2.5:
            reasons.append(f"apex {abs(c.min_speed_diff_kph):.0f} km/h slower")
        if c.front_lockup:
            reasons.append("front lockup on entry")
        if c.rear_wheelspin:
            reasons.append("rear wheelspin on exit")
        if c.oversteer_corrections >= 2:
            reasons.append("mid-corner oversteer corrections")
        detail = ", ".join(reasons) if reasons else f"exit delta {c.exit_delta_s:+.2f}s"
        tips.append(f"{c.name} ({c.delta_vs_best_s:+.2f}s): {detail}.")
    return tips
