from __future__ import annotations

import ctypes
import math
import mmap
import sys
import time
from abc import ABC, abstractmethod
from pathlib import Path

from backend.telemetry.models import (
    RawConditionsData,
    RawDriverEntry,
    TelemetryBundle,
    TelemetryFrame,
    WheelArray,
)
from backend.telemetry.r3e_struct import (
    R3E_SHARED_MEMORY_NAME,
    R3E_VERSION_MAJOR,
    R3E_VERSION_MINOR,
    R3EDriverData,
    R3EShared,
    shared_to_bundle,
)


class TelemetrySource(ABC):
    @abstractmethod
    def read_frame(self) -> TelemetryFrame | None:
        """Read next frame, or return None if simulator is not ready."""

    def read_bundle(self, include_rivals: bool = True) -> TelemetryBundle | None:
        """Read next TelemetryBundle (default adapter wraps read_frame for v1 sources)."""
        frame = self.read_frame()
        return TelemetryBundle(frame=frame) if frame is not None else None

    def status_info(self) -> dict:
        return {"source": self.__class__.__name__, "connected": True}

    def close(self) -> None:
        pass


class R3ESharedMemorySource(TelemetrySource):
    """Reads RaceRoom Racing Experience ($R3E) Windows shared memory directly."""

    def __init__(self) -> None:
        self._mmap: mmap.mmap | None = None
        self._version_checked = False
        self._version_warning: str | None = None

    def _ensure_open(self) -> bool:
        if self._mmap is not None:
            return True
        if sys.platform != "win32":
            return False
        try:
            size = ctypes.sizeof(R3EShared)
            self._mmap = mmap.mmap(-1, size, R3E_SHARED_MEMORY_NAME, access=mmap.ACCESS_READ)
            return True
        except OSError:
            self._mmap = None
            return False

    def read_bundle(self, include_rivals: bool = True) -> TelemetryBundle | None:
        if not self._ensure_open():
            return None
        assert self._mmap is not None
        self._mmap.seek(0)
        buf = self._mmap.read(ctypes.sizeof(R3EShared))
        if len(buf) < ctypes.sizeof(R3EShared):
            return None
        shared = R3EShared.from_buffer_copy(buf)
        if not self._version_checked and shared.version_major > 0:
            self._version_checked = True
            expected_offset = R3EShared.num_cars.offset
            if (
                shared.version_major != R3E_VERSION_MAJOR
                or shared.version_minor != R3E_VERSION_MINOR
                or shared.driver_data_size != ctypes.sizeof(R3EDriverData)
                or shared.all_drivers_offset != expected_offset
            ):
                self._version_warning = (
                    f"R3E struct {shared.version_major}.{shared.version_minor} "
                    f"(offset={shared.all_drivers_offset}, driver_size={shared.driver_data_size}) "
                    f"differs from compiled {R3E_VERSION_MAJOR}.{R3E_VERSION_MINOR} "
                    f"(offset={expected_offset}, driver_size={ctypes.sizeof(R3EDriverData)})"
                )
        if shared.car_speed < -0.5 or shared.layout_length <= 0:
            return None
        if not include_rivals or self._version_warning is not None:
            from backend.telemetry.r3e_struct import extract_raw_conditions, shared_to_telemetry_frame

            return TelemetryBundle(
                frame=shared_to_telemetry_frame(shared, time.time()),
                raw_rivals=[],
                raw_conditions=extract_raw_conditions(shared) if self._version_warning is None else None,
            )
        return shared_to_bundle(shared, time.time())

    def read_frame(self) -> TelemetryFrame | None:
        bundle = self.read_bundle()
        return bundle.frame if bundle is not None else None

    def status_info(self) -> dict:
        return {
            "source": "r3e_shm",
            "connected": self._mmap is not None,
            "platform": sys.platform,
            "version_warning": self._version_warning,
        }

    def close(self) -> None:
        if self._mmap is not None:
            self._mmap.close()
            self._mmap = None


class JsonlReplaySource(TelemetrySource):
    """Replays recorded TelemetryFrame JSONL files."""

    def __init__(self, path: str | Path, loop: bool = True) -> None:
        self.path = Path(path)
        self.loop = loop
        self._frames: list[TelemetryFrame] = []
        self._idx = 0
        if self.path.exists():
            with self.path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        self._frames.append(TelemetryFrame.model_validate_json(line))

    def read_frame(self) -> TelemetryFrame | None:
        if not self._frames:
            return None
        frame = self._frames[self._idx].model_copy(update={"timestamp": time.time()})
        self._idx += 1
        if self._idx >= len(self._frames):
            if self.loop:
                self._idx = 0
            else:
                self._idx = len(self._frames) - 1
        return frame

    def status_info(self) -> dict:
        return {"source": "jsonl_replay", "connected": len(self._frames) > 0, "frames": len(self._frames)}


class SyntheticRaceRoomSimulator(TelemetrySource):
    """
    Deterministic multi-lap, multi-car RaceRoom simulator for automated tests and live UI preview.
    Models a 4000m circuit with 4 distinct corners, realistic speed/brake/throttle/steering curves,
    progressive tire heating & wear, fuel consumption, lap-specific driving mistakes,
    6-car multiclass rivals, and full session/flag/surface conditions.
    """

    TRACK_LENGTH = 4000.0
    CORNERS = [
        (450.0, 560.0, 720.0, 1.0, 88.0),
        (1320.0, 1430.0, 1590.0, -1.0, 118.0),
        (2250.0, 2380.0, 2560.0, 1.0, 145.0),
        (3200.0, 3310.0, 3470.0, -1.0, 96.0),
    ]

    def __init__(self, dt: float = 1.0 / 60.0, real_time: bool = False) -> None:
        self.dt = dt
        self.real_time = real_time
        self.t = 0.0
        self.lap_number = 1
        self.completed_laps = 0
        self.dist = 0.0
        self.lap_time = 0.0
        self.best_lap = -1.0
        self.prev_lap = -1.0
        self.fuel_left = 26.0
        self.fuel_capacity = 80.0
        self.tire_wear = [1.0, 1.0, 1.0, 1.0]
        self.tire_temp = [78.0, 79.0, 81.0, 80.0]
        self.gap_front = 2.8
        self.gap_behind = 3.4
        self._last_wall = time.perf_counter()

    def _profile_at_distance(self, d: float, lap: int) -> tuple[float, float, float, float, bool, bool]:
        for idx, (s_m, apex_m, e_m, direction, apex_kph) in enumerate(self.CORNERS):
            early_shift = -12.0 if (lap == 2 and idx == 0) else 0.0
            brake_start = s_m + early_shift
            if brake_start <= d < apex_m:
                frac = (d - brake_start) / max(1.0, apex_m - brake_start)
                target_kph = 235.0 - (235.0 - apex_kph) * (frac**0.75)
                if lap == 2 and idx == 0:
                    target_kph -= 4.0
                brake = max(0.0, min(1.0, 0.95 * (1.0 - 0.65 * frac)))
                throttle = 0.0
                steer = direction * min(0.85, max(0.0, (frac - 0.35) * 1.3))
                lockup = lap == 3 and idx == 0 and 0.25 < frac < 0.45
                return target_kph, throttle, brake, steer, lockup, False
            if apex_m <= d <= e_m:
                frac = (d - apex_m) / max(1.0, e_m - apex_m)
                target_kph = apex_kph + (200.0 - apex_kph) * (frac**1.15)
                brake = 0.0
                throttle = min(1.0, 0.35 + 0.65 * frac)
                steer = direction * max(0.0, 0.85 * (1.0 - frac))
                wheelspin = lap == 2 and idx == 3 and 0.15 < frac < 0.40
                return target_kph, throttle, brake, steer, False, wheelspin

        return 235.0, 1.0, 0.0, 0.0, False, False

    def _xy_at_dist(self, d: float) -> tuple[float, float]:
        theta = (d / self.TRACK_LENGTH) * 2.0 * math.pi
        pos_x = 450.0 * math.cos(theta) + 80.0 * math.sin(2.0 * theta)
        pos_z = 260.0 * math.sin(theta) + 60.0 * math.cos(3.0 * theta)
        return pos_x, pos_z

    def read_bundle(self, include_rivals: bool = True) -> TelemetryBundle:
        if self.real_time:
            now = time.perf_counter()
            sleep_for = self.dt - (now - self._last_wall)
            if sleep_for > 0:
                time.sleep(sleep_for)
            self._last_wall = time.perf_counter()

        kph, throttle, brake, steer, lockup, wheelspin = self._profile_at_distance(self.dist, self.lap_number)
        mps = kph / 3.6
        self.dist += mps * self.dt
        self.lap_time += self.dt
        self.t += self.dt

        fuel_rate_per_m = 2.6 / self.TRACK_LENGTH
        self.fuel_left = max(0.0, self.fuel_left - mps * self.dt * fuel_rate_per_m)

        heat_gain = abs(steer) * 0.015 + brake * 0.02 + throttle * 0.005
        for i in range(4):
            rear_bonus = 0.018 if i >= 2 else 0.008
            self.tire_temp[i] = min(116.0, self.tire_temp[i] + (heat_gain + rear_bonus - 0.011) * self.dt * 6.0)
            self.tire_wear[i] = max(0.1, self.tire_wear[i] - (0.000018 if i < 2 else 0.000024) * self.dt * (mps / 45.0))

        if self.dist >= self.TRACK_LENGTH:
            self.dist -= self.TRACK_LENGTH
            self.prev_lap = self.lap_time
            if self.best_lap < 0 or self.lap_time < self.best_lap:
                self.best_lap = self.lap_time
            self.completed_laps += 1
            self.lap_number += 1
            self.lap_time = 0.0
            self.gap_front = max(0.3, self.gap_front - 0.35)
            self.gap_behind += 0.15

        pos_x, pos_z = self._xy_at_dist(self.dist)
        lat_g = steer * min(2.2, (mps**2) / 1400.0)
        long_g = -brake * 1.8 + throttle * 0.75

        fl_wheel_spd = mps * (0.62 if lockup else 1.0)
        rl_wheel_spd = mps * (1.28 if wheelspin else 1.0)
        gear = max(1, min(6, int(kph // 42) + 1))
        rpm = 3800.0 + ((kph % 42.0) / 42.0) * 4100.0
        sector = 1 if self.dist < 1330.0 else (2 if self.dist < 2660.0 else 3)

        frame = TelemetryFrame(
            timestamp=time.time() if self.real_time else 1700000000.0 + self.t,
            track_name="Circuit de Spa-Francorchamps (Sim)",
            layout_name="Grand Prix",
            car_name="GT3 Class Car",
            player_name="You",
            player_slot_id=4,
            player_user_id=1004,
            player_class_id=1703,
            player_model_id=9001,
            position_class=4,
            track_sector=sector,
            session_type=2,
            session_phase=5,
            completed_laps=self.completed_laps,
            lap_number=self.lap_number,
            current_lap_valid=True,
            lap_time_current=self.lap_time,
            lap_time_previous=self.prev_lap,
            lap_time_best=self.best_lap,
            time_delta_best=(0.18 if self.lap_number == 2 else -0.05),
            track_length=self.TRACK_LENGTH,
            lap_distance=self.dist,
            lap_distance_fraction=self.dist / self.TRACK_LENGTH,
            pos_x=pos_x,
            pos_y=0.0,
            pos_z=pos_z,
            car_speed_mps=mps,
            car_speed_kph=kph,
            throttle=throttle,
            brake=brake,
            steer_input=steer,
            gear=gear,
            rpm=rpm,
            max_rpm=8400.0,
            abs_active=lockup,
            tc_active=wheelspin,
            lat_g=lat_g,
            long_g=long_g,
            tire_temp_center=WheelArray(fl=self.tire_temp[0], fr=self.tire_temp[1], rl=self.tire_temp[2], rr=self.tire_temp[3]),
            tire_temp_inner=WheelArray(fl=self.tire_temp[0] + 2, fr=self.tire_temp[1] + 2, rl=self.tire_temp[2] + 3, rr=self.tire_temp[3] + 3),
            tire_temp_outer=WheelArray(fl=self.tire_temp[0] - 2, fr=self.tire_temp[1] - 2, rl=self.tire_temp[2] - 2, rr=self.tire_temp[3] - 2),
            tire_wear=WheelArray(fl=self.tire_wear[0], fr=self.tire_wear[1], rl=self.tire_wear[2], rr=self.tire_wear[3]),
            tire_speed_mps=WheelArray(fl=fl_wheel_spd, fr=mps, rl=rl_wheel_spd, rr=mps),
            brake_temp=WheelArray(
                fl=340 + brake * 320,
                fr=340 + brake * 320,
                rl=290 + brake * 220,
                rr=290 + brake * 220,
            ),
            fuel_left=self.fuel_left,
            fuel_capacity=self.fuel_capacity,
            fuel_per_lap=2.6,
            position=4,
            num_cars=6,
            time_delta_front=self.gap_front,
            time_delta_behind=self.gap_behind,
            pit_window_status=2 if self.lap_number >= 2 else 1,
            number_of_laps=20,
            tire_grip=WheelArray(fl=0.98, fr=0.98, rl=0.97, rr=0.97),
            tire_on_mtrl=[1, 1, 1, 1],
            headlights=1,
        )

        # Build 6-car multiclass grid
        rival_specs = [
            (1, "L. Vanthoor", 1, 1703, 1, 1, 320.0, 2.2, 0.0, 2, -1),
            (2, "K. Estre", 911, 1703, 2, 2, 210.0, 1.4, 2.2, 2, -1),
            (3, "M. Engel", 4, 1703, 3, 3, self.gap_front * mps, self.gap_front, 1.4, 3, -1),
            (4, "You", 77, 1703, 4, 4, 0.0, self.gap_behind, self.gap_front, 3, -1),
            (5, "R. Marciello", 88, 1703, 5, 5, -self.gap_behind * mps, 4.1, self.gap_behind, 3, -1),
            (6, "J. Gounon (GT4)", 22, 1704, 6, 1, -650.0, -1.0, 4.1, 4, 0),
        ]
        raw_rivals: list[RawDriverEntry] = []
        for slot_id, name, num, cid, place, pclass, d_off, d_behind, d_front, sub, pen in rival_specs:
            r_dist = (self.dist + d_off) % self.TRACK_LENGTH
            rx, rz = self._xy_at_dist(r_dist)
            raw_rivals.append(
                RawDriverEntry(
                    slot_id=slot_id,
                    user_id=1000 + slot_id,
                    driver_name=name,
                    car_number=num,
                    class_id=cid,
                    place=place,
                    place_class=pclass,
                    lap_distance=r_dist,
                    lap_distance_fraction=r_dist / self.TRACK_LENGTH,
                    pos_x=rx,
                    pos_z=rz,
                    track_sector=1 if r_dist < 1330 else (2 if r_dist < 2660 else 3),
                    completed_laps=self.completed_laps,
                    car_speed_mps=mps,
                    time_delta_front=d_front,
                    time_delta_behind=d_behind,
                    tire_subtype_front=sub,
                    tire_subtype_rear=sub,
                    sector_time_previous_self=[26.2, 54.0, 81.4],
                    sector_time_best_self=[25.9, 53.6, 80.9],
                    penalty_type=pen,
                )
            )

        raw_cond = RawConditionsData(
            flag_green=1,
            flag_yellow=0,
            sector_yellow=[0, 0, 0],
            game_mode=3,
            session_type=2,
            session_phase=5,
            session_length_format=1,
            number_of_laps=20,
            session_pit_speed_limit_mps=60.0 / 3.6,
            tire_wear_active=1,
            fuel_use_active=1,
            pit_window_status=2 if self.lap_number >= 2 else 1,
            pit_window_start=2,
            pit_window_end=15,
            damage_engine=1.0,
            damage_transmission=1.0,
            damage_aerodynamics=1.0,
            damage_suspension=1.0,
            tire_subtype_front=3,
            tire_subtype_rear=3,
            tire_grip=frame.tire_grip,
            tire_on_mtrl=[1, 1, 1, 1],
            headlights=1,
        )
        return TelemetryBundle(frame=frame, raw_rivals=raw_rivals, raw_conditions=raw_cond)

    def read_frame(self) -> TelemetryFrame:
        return self.read_bundle().frame
