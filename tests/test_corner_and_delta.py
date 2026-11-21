from backend.analysis.corner_detector import (
    analyze_corner_metrics,
    detect_corners,
    generate_coaching_tips,
)
from backend.telemetry.session_store import compute_delta_trace, resample_lap_by_distance
from backend.telemetry.sources import SyntheticRaceRoomSimulator


def _collect_laps(num_laps: int = 3):
    sim = SyntheticRaceRoomSimulator(dt=1.0 / 60.0, real_time=False)
    laps: dict[int, list] = {}
    while len(laps) <= num_laps:
        f = sim.read_frame()
        if f.lap_number > num_laps:
            break
        laps.setdefault(f.lap_number, []).append(f)
    return laps


def test_corner_segmentation_and_coaching_flags():
    laps = _collect_laps(3)
    assert set(laps.keys()) == {1, 2, 3}

    s1 = resample_lap_by_distance(laps[1], SyntheticRaceRoomSimulator.TRACK_LENGTH, step_m=2.0)
    s2 = resample_lap_by_distance(laps[2], SyntheticRaceRoomSimulator.TRACK_LENGTH, step_m=2.0)
    s3 = resample_lap_by_distance(laps[3], SyntheticRaceRoomSimulator.TRACK_LENGTH, step_m=2.0)

    corners = detect_corners(s1)
    assert len(corners) == 4, f"Expected 4 corners, got {len(corners)}"

    m1 = analyze_corner_metrics(1, laps[1], s1, corners)
    ref_map = {c.corner_id: c for c in m1}

    # Lap 2 has -12m early braking in T1 and rear wheelspin in T4
    m2 = analyze_corner_metrics(2, laps[2], s2, corners, ref_samples=s1, ref_corner_metrics=ref_map)
    t1_lap2 = m2[0]
    t4_lap2 = m2[3]
    assert t1_lap2.brake_point_diff_m is not None and t1_lap2.brake_point_diff_m < -5.0
    assert t1_lap2.delta_vs_best_s > 0.05
    assert t4_lap2.rear_wheelspin is True

    tips = generate_coaching_tips(m2, top_n=2)
    assert len(tips) >= 1
    assert any("T1" in tip or "T4" in tip for tip in tips)

    # Lap 3 has front lockup in T1
    m3 = analyze_corner_metrics(3, laps[3], s3, corners, ref_samples=s1, ref_corner_metrics=ref_map)
    assert m3[0].front_lockup is True

    delta_trace = compute_delta_trace(s2, s1)
    assert len(delta_trace) == len(s2)
    assert delta_trace[-1].delta_s > 0.0
