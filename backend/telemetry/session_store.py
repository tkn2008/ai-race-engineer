from __future__ import annotations

import json
import sqlite3
from abc import ABC, abstractmethod
from pathlib import Path
import numpy as np

from backend.telemetry.models import (
    CornerMetrics,
    DistanceSample,
    LapSummary,
    RadioEvent,
    TelemetryFrame,
    VisionEvaluation,
    WheelArray,
)


class ExporterPlugin(ABC):
    """Extension hook for future exporters (e.g. MoTeC .ld/.ldx)."""

    @abstractmethod
    def export_lap(self, session_id: str, lap_number: int, samples: list[DistanceSample]) -> Path | None:
        pass


def resample_lap_by_distance(frames: list[TelemetryFrame], track_length: float, step_m: float = 2.0) -> list[DistanceSample]:
    """Resample raw time-series frames onto a uniform track-distance grid for exact trace overlays."""
    if len(frames) < 5:
        return []
    ordered = sorted(frames, key=lambda f: f.lap_distance)
    dists = np.array([f.lap_distance for f in ordered], dtype=float)
    # Remove duplicate distances for np.interp monotonicity
    unique_mask = np.concatenate(([True], np.diff(dists) > 0.05))
    dists = dists[unique_mask]
    filtered = [f for f, keep in zip(ordered, unique_mask) if keep]
    if len(dists) < 4:
        return []

    max_d = min(track_length, float(dists[-1]))
    min_d = max(0.0, float(dists[0]))
    if max_d - min_d < 20.0:
        return []

    grid = np.arange(min_d, max_d, step_m, dtype=float)
    elapsed_raw = np.array([f.lap_time_current for f in filtered], dtype=float)
    speed_raw = np.array([f.car_speed_kph for f in filtered], dtype=float)
    thr_raw = np.array([f.throttle for f in filtered], dtype=float)
    brk_raw = np.array([f.brake for f in filtered], dtype=float)
    str_raw = np.array([f.steer_input for f in filtered], dtype=float)
    gear_raw = np.array([f.gear for f in filtered], dtype=float)
    lat_raw = np.array([f.lat_g for f in filtered], dtype=float)
    long_raw = np.array([f.long_g for f in filtered], dtype=float)
    px_raw = np.array([f.pos_x for f in filtered], dtype=float)
    pz_raw = np.array([f.pos_z for f in filtered], dtype=float)

    elapsed_g = np.interp(grid, dists, elapsed_raw)
    speed_g = np.interp(grid, dists, speed_raw)
    thr_g = np.interp(grid, dists, thr_raw)
    brk_g = np.interp(grid, dists, brk_raw)
    str_g = np.interp(grid, dists, str_raw)
    gear_g = np.rint(np.interp(grid, dists, gear_raw)).astype(int)
    lat_g = np.interp(grid, dists, lat_raw)
    long_g = np.interp(grid, dists, long_raw)
    px_g = np.interp(grid, dists, px_raw)
    pz_g = np.interp(grid, dists, pz_raw)

    return [
        DistanceSample(
            dist_m=float(grid[i]),
            elapsed_s=float(elapsed_g[i]),
            speed_kph=float(speed_g[i]),
            throttle=float(thr_g[i]),
            brake=float(brk_g[i]),
            steer=float(str_g[i]),
            gear=int(gear_g[i]),
            lat_g=float(lat_g[i]),
            long_g=float(long_g[i]),
            pos_x=float(px_g[i]),
            pos_z=float(pz_g[i]),
        )
        for i in range(len(grid))
    ]


def compute_delta_trace(lap_samples: list[DistanceSample], ref_samples: list[DistanceSample]) -> list[DistanceSample]:
    """Compute cumulative time delta (positive = slower than reference) aligned by distance."""
    if not lap_samples or not ref_samples:
        return lap_samples
    ref_d = np.array([s.dist_m for s in ref_samples], dtype=float)
    ref_t = np.array([s.elapsed_s for s in ref_samples], dtype=float)
    out: list[DistanceSample] = []
    for s in lap_samples:
        ref_elapsed = float(np.interp(s.dist_m, ref_d, ref_t))
        out.append(s.model_copy(update={"delta_s": s.elapsed_s - ref_elapsed}))
    return out


class SessionStore:
    """SQLite + JSON trace store for sessions, laps, corner metrics, and radio logs."""

    def __init__(self, data_dir: str | Path = "data") -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.traces_dir = self.data_dir / "traces"
        self.traces_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "race_engineer.db"
        self.exporters: list[ExporterPlugin] = []
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    created_at REAL NOT NULL,
                    track_name TEXT NOT NULL,
                    layout_name TEXT NOT NULL,
                    car_name TEXT NOT NULL,
                    session_type INTEGER NOT NULL,
                    track_length REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS laps (
                    session_id TEXT NOT NULL,
                    lap_number INTEGER NOT NULL,
                    lap_time_s REAL NOT NULL,
                    valid INTEGER NOT NULL,
                    is_best INTEGER NOT NULL,
                    fuel_used_l REAL NOT NULL,
                    summary_json TEXT NOT NULL,
                    PRIMARY KEY (session_id, lap_number)
                );
                CREATE TABLE IF NOT EXISTS radio_events (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    speaker TEXT NOT NULL,
                    priority TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'strategy',
                    lap_number INTEGER NOT NULL,
                    text TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS vision_observations (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    trigger TEXT NOT NULL,
                    lap_number INTEGER NOT NULL,
                    lap_distance_m REAL NOT NULL,
                    corner_name TEXT,
                    driving_score INTEGER,
                    driving_line_rating TEXT NOT NULL,
                    evaluation_json TEXT NOT NULL
                );
                """
            )
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(radio_events)").fetchall()}
            if "category" not in cols:
                conn.execute("ALTER TABLE radio_events ADD COLUMN category TEXT NOT NULL DEFAULT 'strategy'")

    def create_session(
        self,
        session_id: str,
        created_at: float,
        track_name: str,
        layout_name: str,
        car_name: str,
        session_type: int,
        track_length: float,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sessions
                (session_id, created_at, track_name, layout_name, car_name, session_type, track_length)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (session_id, created_at, track_name, layout_name, car_name, session_type, track_length),
            )

    def save_lap(
        self,
        summary: LapSummary,
        samples: list[DistanceSample],
    ) -> None:
        if summary.is_best:
            with self._connect() as conn:
                conn.execute("UPDATE laps SET is_best = 0 WHERE session_id = ?", (summary.session_id,))

        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO laps
                (session_id, lap_number, lap_time_s, valid, is_best, fuel_used_l, summary_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    summary.session_id,
                    summary.lap_number,
                    summary.lap_time_s,
                    1 if summary.valid else 0,
                    1 if summary.is_best else 0,
                    summary.fuel_used_l,
                    summary.model_dump_json(),
                ),
            )

        trace_file = self.traces_dir / f"{summary.session_id}_lap_{summary.lap_number}.json"
        trace_file.write_text(json.dumps([s.model_dump() for s in samples]), encoding="utf-8")

        for exp in self.exporters:
            exp.export_lap(summary.session_id, summary.lap_number, samples)

    def save_radio_event(self, session_id: str, event: RadioEvent) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO radio_events
                (id, session_id, timestamp, speaker, priority, category, lap_number, text)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    session_id,
                    event.timestamp,
                    event.speaker,
                    event.priority.value,
                    event.category,
                    event.lap_number,
                    event.text,
                ),
            )

    def list_sessions(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT s.*, COUNT(l.lap_number) as lap_count, MIN(CASE WHEN l.valid=1 THEN l.lap_time_s END) as best_lap_s
                FROM sessions s
                LEFT JOIN laps l ON s.session_id = l.session_id
                GROUP BY s.session_id
                ORDER BY s.created_at DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_session_laps(self, session_id: str) -> list[LapSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT summary_json FROM laps WHERE session_id = ? ORDER BY lap_number ASC",
                (session_id,),
            ).fetchall()
            return [LapSummary.model_validate_json(r["summary_json"]) for r in rows]

    def get_lap_trace(self, session_id: str, lap_number: int) -> list[DistanceSample]:
        trace_file = self.traces_dir / f"{session_id}_lap_{lap_number}.json"
        if not trace_file.exists():
            return []
        raw = json.loads(trace_file.read_text(encoding="utf-8"))
        return [DistanceSample.model_validate(item) for item in raw]

    def get_radio_history(self, session_id: str, limit: int = 50) -> list[RadioEvent]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM radio_events WHERE session_id = ? ORDER BY timestamp DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
            return [
                RadioEvent(
                    id=r["id"],
                    timestamp=r["timestamp"],
                    speaker=r["speaker"],
                    priority=r["priority"],
                    category=r["category"] if "category" in r.keys() and r["category"] else "strategy",
                    text=r["text"],
                    lap_number=r["lap_number"],
                )
                for r in reversed(rows)
            ]

    def save_vision_observation(self, session_id: str, ev: VisionEvaluation) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO vision_observations
                (id, session_id, timestamp, trigger, lap_number, lap_distance_m, corner_name, driving_score, driving_line_rating, evaluation_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev.id,
                    session_id,
                    ev.timestamp,
                    ev.trigger,
                    ev.lap_number,
                    ev.lap_distance_m,
                    ev.corner_name,
                    ev.driving_score,
                    ev.driving_line_rating,
                    ev.model_dump_json(),
                ),
            )

    def get_vision_observations(self, session_id: str, limit: int = 20) -> list[VisionEvaluation]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT evaluation_json FROM vision_observations WHERE session_id = ? ORDER BY timestamp DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
            return [VisionEvaluation.model_validate_json(r["evaluation_json"]) for r in rows]


def summarize_wheel_temps(frames: list[TelemetryFrame]) -> WheelArray:
    if not frames:
        return WheelArray()
    return WheelArray(
        fl=float(np.mean([f.tire_temp_center.fl for f in frames])),
        fr=float(np.mean([f.tire_temp_center.fr for f in frames])),
        rl=float(np.mean([f.tire_temp_center.rl for f in frames])),
        rr=float(np.mean([f.tire_temp_center.rr for f in frames])),
    )
