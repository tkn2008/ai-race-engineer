from __future__ import annotations

import ctypes
import json
import math
import mmap
import sys
import time
from abc import ABC, abstractmethod
from pathlib import Path

from backend.telemetry.models import TelemetryFrame, WheelArray
from backend.telemetry.r3e_struct import (
    R3E_SHARED_MEMORY_NAME,
    R3E_VERSION_MAJOR,
    R3E_VERSION_MINOR,
    R3EDriverData,
    R3EShared,
    shared_to_telemetry_frame,
)


class TelemetrySource(ABC):
    @abstractmethod
    def read_frame(self) -> TelemetryFrame | None:
        """Read next frame, or return None if simulator is not ready."""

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

    def read_frame(self) -> TelemetryFrame | None:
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
            if (
                shared.version_major != R3E_VERSION_MAJOR
                or shared.version_minor != R3E_VERSION_MINOR
                or shared.driver_data_size != ctypes.sizeof(R3EDriverData)
            ):
                self._version_warning = (
                    f"R3E struct version {shared.version_major}.{shared.version_minor} "
                    f"(driver_data_size={shared.driver_data_size}) differs from compiled "
                    f"{R3E_VERSION_MAJOR}.{R3E_VERSION_MINOR} ({ctypes.sizeof(R3EDriverData)})"
                )
        if shared.car_speed < -0.5 or shared.layout_length <= 0:
            return None
        return shared_to_telemetry_frame(shared, time.time())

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
    Deterministic multi-lap RaceRoom simulator for automated tests and live UI preview.
    Models a 4000m circuit with 4 distinct corners, realistic speed/brake/throttle/steering curves,
    progressive tire heating & wear, fuel consumption, and lap-specific driving mistakes.
    """

    TRACK_LENGTH = 4000.0
    # Corner specs: (start_m, apex_m, end_m, direction, target_apex_kph)
    CORNERS = [
        (450.0, 560.0, 720.0, 1.0, 88.0),    # T1 Hairpin (Right)
        (1320.0, 1430.0, 1590.0, -1.0, 118.0),  # T2 Medium Left
        (2250.0, 2380.0, 2560.0, 1.0, 145.0),   # T3 Fast Sweeper (Right)
        (3200.0, 3310.0, 3470.0, -1.0, 96.0),   # T4 Chicane Exit (Left)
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
        """Returns (target_kph, throttle, brake, steer, lockup, wheelspin)."""
        # Inject realistic lap variations:
        # Lap 1: clean baseline (~PB)
        # Lap 2: slightly slower & brakes 12m early into T1 + slight rear wheelspin out of T4
        # Lap 3: pushes hard, front lockup into T1, faster T3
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
                lockup = (lap == 3 and idx == 0 and 0.25 < frac < 0.45)
                return target_kph, throttle, brake, steer, lockup, False
            if apex_m <= d <= e_m:
                frac = (d - apex_m) / max(1.0, e_m - apex_m)
                target_kph = apex_kph + (200.0 - apex_kph) * (frac**1.15)
                brake = 0.0
                throttle = min(1.0, 0.35 + 0.65 * frac)
                steer = direction * max(0.0, 0.85 * (1.0 - frac))
                wheelspin = (lap == 2 and idx == 3 and 0.15 < frac < 0.40)
                return target_kph, throttle, brake, steer, False, wheelspin

        # Straightaways
        return 235.0, 1.0, 0.0, 0.0, False, False

    def read_frame(self) -> TelemetryFrame:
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

        # Fuel & tire progression
        fuel_rate_per_m = 2.6 / self.TRACK_LENGTH
        self.fuel_left = max(0.0, self.fuel_left - mps * self.dt * fuel_rate_per_m)

        heat_gain = (abs(steer) * 0.015 + brake * 0.02 + throttle * 0.005)
        for i in range(4):
            # Rear tires heat slightly faster under throttle/wheelspin (simulates thermal management)
            rear_bonus = 0.018 if i >= 2 else 0.008
            self.tire_temp[i] = min(116.0, self.tire_temp[i] + (heat_gain + rear_bonus - 0.011) * self.dt * 6.0)
            self.tire_wear[i] = max(0.1, self.tire_wear[i] - (0.000018 if i < 2 else 0.000024) * self.dt * (mps / 45.0))

        # Lap rollover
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

        # Simple oval-like 2D circuit coordinates for track map rendering
        theta = (self.dist / self.TRACK_LENGTH) * 2.0 * math.pi
        pos_x = 450.0 * math.cos(theta) + 80.0 * math.sin(2.0 * theta)
        pos_z = 260.0 * math.sin(theta) + 60.0 * math.cos(3.0 * theta)

        lat_g = steer * min(2.2, (mps**2) / 1400.0)
        long_g = -brake * 1.8 + throttle * 0.75

        fl_wheel_spd = mps * (0.62 if lockup else 1.0)
        rl_wheel_spd = mps * (1.28 if wheelspin else 1.0)
        gear = max(1, min(6, int(kph // 42) + 1))
        rpm = 3800.0 + ((kph % 42.0) / 42.0) * 4100.0

        return TelemetryFrame(
            timestamp=time.time() if self.real_time else 1700000000.0 + self.t,
            track_name="Circuit de Spa-Francorchamps (Sim)",
            layout_name="Grand Prix",
            car_name="GT3 Class Car",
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
            num_cars=20,
            time_delta_front=self.gap_front,
            time_delta_behind=self.gap_behind,
            number_of_laps=20,
        )
