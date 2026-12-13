from __future__ import annotations

import asyncio
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.ai.engineer import EngineerOrchestrator, has_vision_intent
from backend.analysis.conditions_engine import ConditionsEngine
from backend.analysis.corner_detector import (
    analyze_corner_metrics,
    detect_corners,
    generate_coaching_tips,
)
from backend.analysis.rival_tracker import RivalTracker
from backend.analysis.strategy_engine import StrategyAlert, StrategyEngine
from backend.config import AppConfig, load_config
from backend.telemetry.models import (
    CornerDefinition,
    CornerMetrics,
    DistanceSample,
    LapSummary,
    RadioEvent,
    RadioPriority,
    RivalsSummary,
    SessionConditions,
    StrategyState,
    TelemetryBundle,
    TelemetryFrame,
    VisionConfig,
    VisionEvaluation,
)
from backend.telemetry.session_store import (
    SessionStore,
    compute_delta_trace,
    resample_lap_by_distance,
    summarize_wheel_temps,
)
from backend.telemetry.sources import (
    JsonlReplaySource,
    R3ESharedMemorySource,
    SyntheticRaceRoomSimulator,
    TelemetrySource,
)
from backend.vision import (
    CaptureBackend,
    OllamaVisionClient,
    VisionClient,
    VisionCoachingService,
    Win32PrintWindowCapture,
    Win32RaceRoomWindowGuard,
    WindowGuard,
)
from backend.voice.ptt_listener import PTTListener
from backend.voice.stt_tts import LocalVoiceEngine


class RadioAskRequest(BaseModel):
    question: str


class DebriefChatMessage(BaseModel):
    role: str
    content: str


class DebriefChatRequest(BaseModel):
    session_id: str | None = None
    messages: list[DebriefChatMessage]


class VisionAnalyzeRequest(BaseModel):
    question: str | None = None
    trigger: Literal["manual", "radio"] = "manual"
    speak: bool = False


class VisionConfigPatch(BaseModel):
    enabled: bool | None = None
    passive_enabled: bool | None = None
    passive_interval_s: float | None = Field(default=None, ge=5.0)
    passive_on_track_only: bool | None = None
    min_speed_kph: float | None = Field(default=None, ge=0.0)
    model: str | None = None
    require_foreground: bool | None = None
    max_image_width: int | None = Field(default=None, ge=200, le=3840)
    jpeg_quality: int | None = Field(default=None, ge=30, le=95)
    speak_passive_insights: bool | None = None
    passive_radio_cooldown_s: float | None = Field(default=None, ge=5.0)


class VoiceConfigPatch(BaseModel):
    enabled: bool | None = None
    pitwall_readout: bool | None = None
    speak_on_straights_only: bool | None = None


class VoiceSpeakRequest(BaseModel):
    text: str


class RaceEngineerRuntime:
    def __init__(
        self,
        cfg: AppConfig,
        source: TelemetrySource | None = None,
        window_guard: WindowGuard | None = None,
        capture_backend: CaptureBackend | None = None,
        vision_client: VisionClient | None = None,
    ) -> None:
        self.cfg = cfg
        self.ollama_lock = asyncio.Lock()
        self.store = SessionStore(cfg.telemetry.data_dir)
        self.strategy = StrategyEngine()
        self.rivals_engine = RivalTracker()
        self.conditions_engine = ConditionsEngine()
        self.engineer = EngineerOrchestrator(
            cfg.ai,
            speak_on_straights_only=cfg.voice.speak_on_straights_only,
            ollama_lock=self.ollama_lock,
        )
        self.voice = LocalVoiceEngine(cfg.voice)
        self.vision = VisionCoachingService(
            config=cfg.vision,
            window_guard=window_guard or Win32RaceRoomWindowGuard(),
            capture_backend=capture_backend or Win32PrintWindowCapture(),
            vision_client=vision_client or OllamaVisionClient(cfg.ai.ollama_url),
            ollama_lock=self.ollama_lock,
        )
        self.source = source or self._build_source()

        self.session_id: str | None = None
        self.latest_frame: TelemetryFrame | None = None
        self.strategy_state = StrategyState()
        self.rivals_summary = RivalsSummary()
        self.conditions_state = SessionConditions()
        self.corners: list[CornerDefinition] = []
        self.ref_lap_number: int | None = None
        self.ref_samples: list[DistanceSample] = []
        self.ref_corner_metrics: dict[int, CornerMetrics] = {}
        self.completed_laps: list[LapSummary] = []
        self.latest_corners: list[CornerMetrics] = []
        self.radio_events: list[RadioEvent] = []
        self.track_path: list[dict[str, float]] = []
        self.ptt_active = False

        self._live_trace: list[DistanceSample] = []
        self._last_live_trace_dist: float = -100.0
        self._ref_trace_preview: list[DistanceSample] = []
        self._active_track_key: tuple[str, str, int, str] | None = None
        self._current_lap: int | None = None
        self._current_lap_frames: list[TelemetryFrame] = []
        self._lap_start_fuel: float | None = None
        self._clients: set[WebSocket] = set()
        self._running = False
        self._telemetry_task: asyncio.Task | None = None
        self._vision_task: asyncio.Task | None = None
        self._ptt_listener: PTTListener | None = None
        self._last_passive_radio_at: float = 0.0

    def _build_source(self) -> TelemetrySource:
        if self.cfg.telemetry.source == "replay":
            if self.cfg.telemetry.replay_file:
                return JsonlReplaySource(self.cfg.telemetry.replay_file, loop=True)
            return SyntheticRaceRoomSimulator(dt=1.0 / max(10, self.cfg.telemetry.poll_hz), real_time=False)
        return R3ESharedMemorySource()

    async def start(self) -> None:
        self._running = True
        await self.engineer.check_ollama()
        await self.vision.refresh_model_status()
        self._telemetry_task = asyncio.create_task(self._telemetry_loop())

        if self.cfg.voice.enabled:
            loop = asyncio.get_running_loop()
            self._ptt_listener = PTTListener(
                cfg=self.cfg.ptt,
                sample_rate=self.cfg.voice.audio_sample_rate,
                loop=loop,
                on_audio_ready=self._handle_ptt_audio,
                on_state_change=self._handle_ptt_state,
            )
            self._ptt_listener.start()

    async def stop(self) -> None:
        self._running = False
        for task in (self._telemetry_task, self._vision_task):
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        if self._ptt_listener:
            self._ptt_listener.stop()
        self.source.close()

    async def _handle_ptt_state(self, active: bool) -> None:
        self.ptt_active = active
        await self._broadcast({"type": "ptt", "active": active})

    async def _handle_ptt_audio(self, pcm_bytes: bytes) -> None:
        transcript = await asyncio.to_thread(
            self.voice.transcribe_pcm16,
            pcm_bytes,
            self.cfg.voice.audio_sample_rate,
        )
        if transcript:
            await self.handle_driver_question(transcript)

    def _reset_session_state(self, frame: TelemetryFrame) -> None:
        self.session_id = f"r3e_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        self._active_track_key = (frame.track_name, frame.layout_name, frame.session_type, frame.car_name)
        self.store.create_session(
            session_id=self.session_id,
            created_at=time.time(),
            track_name=frame.track_name,
            layout_name=frame.layout_name,
            car_name=frame.car_name,
            session_type=frame.session_type,
            track_length=frame.track_length,
        )
        self.strategy = StrategyEngine()
        self.rivals_engine.reset()
        self.conditions_engine.reset()
        self.engineer.reset()
        self.vision.clear_history()
        self.corners = []
        self.ref_lap_number = None
        self.ref_samples = []
        self.ref_corner_metrics = {}
        self.completed_laps = []
        self.latest_corners = []
        self.radio_events = []
        self.track_path = []
        self._live_trace = []
        self._last_live_trace_dist = -100.0
        self._ref_trace_preview = []
        self._current_lap = frame.lap_number
        self._current_lap_frames = []
        self._lap_start_fuel = frame.fuel_left

    def _ensure_session(self, frame: TelemetryFrame) -> None:
        key = (frame.track_name, frame.layout_name, frame.session_type, frame.car_name)
        if self.session_id is None or self._active_track_key != key:
            self._reset_session_state(frame)

    def _active_corner(self, frame: TelemetryFrame | None) -> CornerDefinition | None:
        if frame is None or not self.corners:
            return None
        for c in self.corners:
            if c.start_m - 30.0 <= frame.lap_distance <= c.end_m + 20.0:
                return c
        return None

    def _finalize_lap(self, completed_lap_num: int, lap_time_s: float, end_frame: TelemetryFrame) -> None:
        if not self.session_id or len(self._current_lap_frames) < 10:
            return
        samples = resample_lap_by_distance(self._current_lap_frames, end_frame.track_length, step_m=2.0)
        if not samples:
            return

        valid = all(f.current_lap_valid for f in self._current_lap_frames)
        actual_time = lap_time_s if lap_time_s > 5.0 else self._current_lap_frames[-1].lap_time_current
        if actual_time <= 5.0:
            return

        if not self.corners:
            self.corners = detect_corners(samples)
        if not self.completed_laps:
            self.track_path = [{"x": round(s.pos_x, 2), "z": round(s.pos_z, 2), "d": round(s.dist_m, 1)} for s in samples[::4]]

        best_prev = min((l.lap_time_s for l in self.completed_laps if l.valid), default=None)
        is_best = valid and (best_prev is None or actual_time < best_prev)

        corner_metrics = analyze_corner_metrics(
            lap_number=completed_lap_num,
            raw_frames=self._current_lap_frames,
            samples=samples,
            corners=self.corners,
            ref_samples=self.ref_samples if self.ref_samples else None,
            ref_corner_metrics=self.ref_corner_metrics if self.ref_corner_metrics else None,
        )

        if is_best or not self.ref_samples:
            self.ref_lap_number = completed_lap_num
            self.ref_samples = samples
            self.ref_corner_metrics = {c.corner_id: c for c in corner_metrics}
            self._ref_trace_preview = samples[::5]  # ~10m spacing for lightweight live overlay

        fuel_used = max(0.0, (self._lap_start_fuel or end_frame.fuel_left) - end_frame.fuel_left)
        summary = LapSummary(
            session_id=self.session_id,
            lap_number=completed_lap_num,
            lap_time_s=actual_time,
            valid=valid,
            is_best=is_best,
            fuel_used_l=fuel_used,
            avg_tire_temp_c=summarize_wheel_temps(self._current_lap_frames),
            end_tire_wear_pct=end_frame.tire_wear.model_copy(
                update={
                    "fl": end_frame.tire_wear.fl * 100.0,
                    "fr": end_frame.tire_wear.fr * 100.0,
                    "rl": end_frame.tire_wear.rl * 100.0,
                    "rr": end_frame.tire_wear.rr * 100.0,
                }
            ),
            corners=corner_metrics,
        )

        samples_with_delta = compute_delta_trace(samples, self.ref_samples) if self.ref_samples else samples
        self.store.save_lap(summary, samples_with_delta)
        self.completed_laps.append(summary)
        self.latest_corners = corner_metrics

        tips = generate_coaching_tips(corner_metrics, top_n=1)
        if tips and not is_best:
            self.engineer.enqueue_alerts([], tips)

        if self.cfg.voice.pitwall_readout:
            mins = int(actual_time // 60)
            secs = actual_time % 60
            time_str = f"{mins} minute {secs:.1f}" if mins > 0 else f"{secs:.1f} seconds"
            if is_best:
                msg = f"Lap {completed_lap_num}, {time_str}, new personal best."
            elif best_prev is not None:
                diff = actual_time - best_prev
                msg = f"Lap {completed_lap_num}, {time_str}, {diff:+.2f} off your best."
            else:
                msg = f"Lap {completed_lap_num} complete, {time_str}."
            if self.rivals_summary.car_ahead and self.rivals_summary.car_ahead.gap_to_player_s is not None:
                ca = self.rivals_summary.car_ahead
                msg += f" {ca.driver_name} is {abs(ca.gap_to_player_s):.1f} ahead."
            self.engineer.enqueue_alerts(
                [StrategyAlert(key=f"lap_readout_{completed_lap_num}", priority=RadioPriority.COACHING, message=msg)],
                [],
            )

    def _append_live_trace(self, frame: TelemetryFrame) -> None:
        if frame.lap_distance - self._last_live_trace_dist < 10.0 and frame.lap_distance >= self._last_live_trace_dist:
            return
        self._last_live_trace_dist = frame.lap_distance
        delta_s = frame.time_delta_best
        if self.ref_samples:
            # Interpolate reference elapsed_s at current lap_distance
            for s in self.ref_samples:
                if s.dist_m >= frame.lap_distance:
                    delta_s = frame.lap_time_current - s.elapsed_s
                    break
        self._live_trace.append(
            DistanceSample(
                dist_m=round(frame.lap_distance, 1),
                elapsed_s=round(frame.lap_time_current, 3),
                speed_kph=round(frame.car_speed_kph, 1),
                throttle=round(frame.throttle, 3),
                brake=round(frame.brake, 3),
                steer=round(frame.steer_input, 3),
                gear=frame.gear,
                lat_g=round(frame.lat_g, 2),
                long_g=round(frame.long_g, 2),
                pos_x=round(frame.pos_x, 2),
                pos_z=round(frame.pos_z, 2),
                delta_s=round(delta_s, 3),
            )
        )
        if not self.completed_laps and len(self.track_path) < 450:
            self.track_path.append(
                {"x": round(frame.pos_x, 2), "z": round(frame.pos_z, 2), "d": round(frame.lap_distance, 1)}
            )

    def process_bundle(self, bundle: TelemetryBundle) -> RadioEvent | None:
        frame = bundle.frame
        self._ensure_session(frame)
        self.latest_frame = frame

        # Gate lap buffering, strategy, and transition alerts while in menus/paused/replay/garage
        if frame.in_menus or frame.paused or frame.game_in_replay or frame.in_garage:
            return None

        if self._current_lap is None:
            self._current_lap = frame.lap_number
            self._lap_start_fuel = frame.fuel_left

        if frame.lap_number > self._current_lap:
            self._finalize_lap(self._current_lap, frame.lap_time_previous, frame)
            self._current_lap = frame.lap_number
            self._current_lap_frames = []
            self._live_trace = []
            self._last_live_trace_dist = -100.0
            self._lap_start_fuel = frame.fuel_left
        elif frame.lap_number < self._current_lap:
            # Session restart / back to lap 1
            if self.completed_laps:
                self._reset_session_state(frame)
            else:
                self._current_lap = frame.lap_number
                self._current_lap_frames = []
                self._live_trace = []
                self._last_live_trace_dist = -100.0
                self._lap_start_fuel = frame.fuel_left

        self._current_lap_frames.append(frame)
        self._append_live_trace(frame)

        avg_lap = (
            sum(l.lap_time_s for l in self.completed_laps[-3:]) / len(self.completed_laps[-3:])
            if self.completed_laps
            else None
        )
        cond_state, cond_alerts = self.conditions_engine.update(frame, bundle.raw_conditions, avg_lap_time_s=avg_lap)
        self.conditions_state = cond_state

        rival_alerts: list[StrategyAlert] = []
        if bundle.raw_rivals:
            rivals_summary, rival_alerts = self.rivals_engine.update(frame, bundle.raw_rivals)
            self.rivals_summary = rivals_summary

        strategy_state, strat_alerts = self.strategy.update(
            frame, estimated_laps_remaining=cond_state.estimated_laps_remaining
        )
        self.strategy_state = strategy_state

        all_alerts = [*strat_alerts, *rival_alerts, *cond_alerts]
        if all_alerts:
            self.engineer.enqueue_alerts(all_alerts, [])

        ready_event = self.engineer.pop_ready_callout(frame)
        if ready_event is not None:
            self._record_radio(ready_event)
        return ready_event

    def process_frame(self, frame: TelemetryFrame) -> RadioEvent | None:
        """Backward-compatible v1 single-frame processing entrypoint."""
        return self.process_bundle(TelemetryBundle(frame=frame))

    def _record_radio(self, event: RadioEvent, session_id: str | None = None) -> None:
        self.radio_events.append(event)
        self.radio_events = self.radio_events[-60:]
        sid = session_id or self.session_id
        if sid:
            self.store.save_radio_event(sid, event)

    def _apply_vision_evaluation(self, ev: VisionEvaluation, session_id: str | None = None) -> None:
        sid = session_id or self.session_id
        if sid and sid == self.session_id:
            self.conditions_engine.apply_visual_conditions(
                lighting=ev.visual_lighting,
                visibility=ev.visual_visibility,
                surface_cue=ev.observed_conditions,
                summary=ev.observed_conditions,
                timestamp=ev.timestamp,
            )
        if sid:
            self.store.save_vision_observation(sid, ev)

    async def _run_passive_vision_bg(self) -> None:
        sid = self.session_id
        try:
            ev = await self.vision.run_passive_step(
                self.latest_frame,
                corner=self._active_corner(self.latest_frame),
                rivals=self.rivals_summary,
                conditions=self.conditions_state,
            )
            if ev is not None:
                self._apply_vision_evaluation(ev, session_id=sid)
                await self._broadcast({"type": "vision_result", "evaluation": ev.model_dump()})
                await self._broadcast({"type": "vision_status", "status": self.vision.get_status(self.latest_frame).model_dump()})
                if self.vision.config.speak_passive_insights and ev.coaching_tip:
                    now = time.time()
                    if now - self._last_passive_radio_at >= self.vision.config.passive_radio_cooldown_s:
                        self._last_passive_radio_at = now
                        self.engineer.enqueue_alerts(
                            [StrategyAlert(key="vision_passive_tip", priority=RadioPriority.COACHING, message=ev.coaching_tip)],
                            [],
                        )
        except Exception:
            pass

    async def handle_driver_question(self, question: str) -> RadioEvent:
        sid = self.session_id
        lap_num = self.latest_frame.lap_number if self.latest_frame else 1
        driver_ev = RadioEvent(
            id=str(uuid.uuid4()),
            timestamp=time.time(),
            speaker="driver",
            priority=RadioPriority.CHAT,
            category="chat",
            text=question,
            lap_number=lap_num,
        )
        self._record_radio(driver_ev, session_id=sid)
        await self._broadcast({"type": "radio", "event": driver_ev.model_dump()})

        if has_vision_intent(question) and self.vision.config.enabled:
            res = await self.vision.analyze_now(
                self.latest_frame,
                corner=self._active_corner(self.latest_frame),
                rivals=self.rivals_summary,
                conditions=self.conditions_state,
                question=question,
                trigger="radio",
            )
            if res.ok and res.evaluation:
                self._apply_vision_evaluation(res.evaluation, session_id=sid)
                await self._broadcast({"type": "vision_result", "evaluation": res.evaluation.model_dump()})
            await self._broadcast({"type": "vision_status", "status": res.status.model_dump()})

        ctx = self.engineer.build_live_context(
            self.latest_frame,
            self.strategy_state,
            self.completed_laps,
            self.latest_corners,
            rivals=self.rivals_summary,
            conditions=self.conditions_state,
            vision_history=self.vision.get_history(limit=3),
        )
        reply_text = await self.engineer.answer_driver_radio(question, ctx)
        eng_ev = RadioEvent(
            id=str(uuid.uuid4()),
            timestamp=time.time(),
            speaker="engineer",
            priority=RadioPriority.TACTICAL,
            category="vision" if has_vision_intent(question) else "strategy",
            text=reply_text,
            lap_number=lap_num,
        )
        self._record_radio(eng_ev, session_id=sid)
        await self._broadcast({"type": "radio", "event": eng_ev.model_dump()})
        asyncio.create_task(self.voice.speak(reply_text))
        return eng_ev

    async def _telemetry_loop(self) -> None:
        poll_interval = 1.0 / max(10, self.cfg.telemetry.poll_hz)
        stream_every = max(1, self.cfg.telemetry.poll_hz // max(1, self.cfg.telemetry.stream_hz))
        rival_every = max(1, self.cfg.telemetry.poll_hz // 10)  # ~10 Hz rival grid parsing
        tick = 0
        while self._running:
            bundle = self.source.read_bundle(include_rivals=(tick % rival_every == 0))
            if bundle is not None:
                radio_ev = self.process_bundle(bundle)
                if radio_ev is not None:
                    await self._broadcast({"type": "radio", "event": radio_ev.model_dump()})
                    asyncio.create_task(self.voice.speak(radio_ev.text))
                if tick % stream_every == 0 and self._clients:
                    await self._broadcast(self.snapshot_payload())
                if self.vision.config.enabled and self.vision.config.passive_enabled:
                    if self._vision_task is None or self._vision_task.done():
                        self._vision_task = asyncio.create_task(self._run_passive_vision_bg())
                tick += 1
            await asyncio.sleep(poll_interval)

    def snapshot_payload(self) -> dict[str, Any]:
        return {
            "type": "telemetry",
            "session_id": self.session_id,
            "source_status": self.source.status_info(),
            "frame": self.latest_frame.model_dump() if self.latest_frame else None,
            "strategy": self.strategy_state.model_dump(),
            "rivals": self.rivals_summary.model_dump(),
            "conditions": self.conditions_state.model_dump(),
            "vision_status": self.vision.get_status(self.latest_frame).model_dump(),
            "corners": [c.model_dump() for c in self.corners],
            "latest_corners": [c.model_dump() for c in self.latest_corners],
            "completed_laps": [l.model_dump() for l in self.completed_laps],
            "live_trace": [s.model_dump() for s in self._live_trace],
            "ref_trace": [s.model_dump() for s in self._ref_trace_preview],
            "track_path": self.track_path,
            "ptt_active": self.ptt_active,
        }

    async def _broadcast(self, payload: dict[str, Any]) -> None:
        if not self._clients:
            return
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)


def create_app(
    cfg: AppConfig | None = None,
    source: TelemetrySource | None = None,
    window_guard: WindowGuard | None = None,
    capture_backend: CaptureBackend | None = None,
    vision_client: VisionClient | None = None,
) -> FastAPI:
    app_cfg = cfg or load_config()
    runtime = RaceEngineerRuntime(
        app_cfg,
        source=source,
        window_guard=window_guard,
        capture_backend=capture_backend,
        vision_client=vision_client,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = runtime
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    app = FastAPI(title="AI Race Engineer (RaceRoom)", version="0.2.0", lifespan=lifespan)
    app.state.runtime = runtime
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        ollama_ok = await runtime.engineer.check_ollama()
        v_status = runtime.vision.get_status(runtime.latest_frame)
        return {
            "ok": True,
            "session_id": runtime.session_id,
            "telemetry": runtime.source.status_info(),
            "ollama": {"online": ollama_ok, "model": app_cfg.ai.model, "url": app_cfg.ai.ollama_url},
            "voice": runtime.voice.status(),
            "vision": {
                "enabled": v_status.config.enabled,
                "passive_enabled": v_status.config.passive_enabled,
                "guard_state": v_status.guard_state,
                "model": v_status.config.model,
                "ollama_vision_ready": v_status.ollama_vision_ready,
            },
        }

    @app.get("/api/state")
    async def state() -> dict[str, Any]:
        snap = runtime.snapshot_payload()
        snap["radio_events"] = [e.model_dump() for e in runtime.radio_events]
        snap["vision_history"] = [v.model_dump() for v in runtime.vision.get_history(limit=20)]
        return snap

    @app.get("/api/rivals")
    async def get_rivals() -> dict[str, Any]:
        return runtime.rivals_summary.model_dump()

    @app.get("/api/conditions")
    async def get_conditions() -> dict[str, Any]:
        return runtime.conditions_state.model_dump()

    @app.get("/api/vision/status")
    async def vision_status() -> dict[str, Any]:
        return runtime.vision.get_status(runtime.latest_frame).model_dump()

    @app.patch("/api/vision/config")
    @app.post("/api/vision/config")
    async def vision_config_update(patch: VisionConfigPatch) -> dict[str, Any]:
        st = runtime.vision.update_config(patch.model_dump(exclude_none=True), frame=runtime.latest_frame)
        if patch.model is not None or patch.enabled:
            st = await runtime.vision.refresh_model_status(frame=runtime.latest_frame)
        await runtime._broadcast({"type": "vision_status", "status": st.model_dump()})
        return st.model_dump()

    @app.post("/api/vision/analyze")
    async def vision_analyze(req: VisionAnalyzeRequest) -> dict[str, Any]:
        sid = runtime.session_id
        res = await runtime.vision.analyze_now(
            runtime.latest_frame,
            corner=runtime._active_corner(runtime.latest_frame),
            rivals=runtime.rivals_summary,
            conditions=runtime.conditions_state,
            question=req.question,
            trigger=req.trigger,
        )
        if res.ok and res.evaluation is not None:
            runtime._apply_vision_evaluation(res.evaluation, session_id=sid)
            await runtime._broadcast({"type": "vision_result", "evaluation": res.evaluation.model_dump()})
            if req.speak and res.evaluation.coaching_tip:
                asyncio.create_task(runtime.voice.speak(res.evaluation.coaching_tip))
        await runtime._broadcast({"type": "vision_status", "status": res.status.model_dump()})
        return res.model_dump()

    @app.get("/api/vision/history")
    async def vision_history(session_id: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
        if session_id and session_id != runtime.session_id:
            return [v.model_dump() for v in runtime.store.get_vision_observations(session_id, limit=limit)]
        return [v.model_dump() for v in runtime.vision.get_history(limit=limit)]

    @app.get("/api/sessions")
    async def list_sessions() -> list[dict]:
        return runtime.store.list_sessions()

    @app.get("/api/sessions/{session_id}/laps")
    async def session_laps(session_id: str) -> list[dict]:
        return [l.model_dump() for l in runtime.store.get_session_laps(session_id)]

    @app.get("/api/sessions/{session_id}/laps/{lap_number}/trace")
    async def lap_trace(session_id: str, lap_number: int) -> dict[str, Any]:
        laps = runtime.store.get_session_laps(session_id)
        samples = runtime.store.get_lap_trace(session_id, lap_number)
        if not samples:
            raise HTTPException(status_code=404, detail="Lap trace not found")
        best_lap = next((l for l in laps if l.is_best), None)
        ref_samples = runtime.store.get_lap_trace(session_id, best_lap.lap_number) if best_lap else []
        if ref_samples and best_lap and best_lap.lap_number != lap_number:
            samples = compute_delta_trace(samples, ref_samples)

        n = max(1, len(samples))
        stats = {
            "top_speed_kph": round(max((s.speed_kph for s in samples), default=0.0), 1),
            "avg_speed_kph": round(sum(s.speed_kph for s in samples) / n, 1),
            "full_throttle_pct": round(sum(1 for s in samples if s.throttle >= 0.95) * 100.0 / n, 1),
            "braking_pct": round(sum(1 for s in samples if s.brake >= 0.08) * 100.0 / n, 1),
            "coasting_pct": round(sum(1 for s in samples if s.throttle < 0.08 and s.brake < 0.08) * 100.0 / n, 1),
            "max_lat_g": round(max((abs(s.lat_g) for s in samples), default=0.0), 2),
            "max_long_g": round(max((abs(s.long_g) for s in samples), default=0.0), 2),
        }
        return {
            "session_id": session_id,
            "lap_number": lap_number,
            "reference_lap_number": best_lap.lap_number if best_lap else None,
            "stats": stats,
            "samples": [s.model_dump() for s in samples],
            "reference_samples": [s.model_dump() for s in ref_samples] if ref_samples else [],
        }

    @app.get("/api/setup")
    async def get_setup() -> dict[str, Any]:
        return {
            "telemetry": app_cfg.telemetry.model_dump(),
            "ai": app_cfg.ai.model_dump(),
            "voice": app_cfg.voice.model_dump(),
            "ptt": app_cfg.ptt.model_dump(),
            "vision": runtime.vision.config.model_dump(),
        }

    @app.post("/api/setup/save")
    async def save_setup(payload: dict[str, Any]) -> dict[str, Any]:
        import tomli_w

        if "telemetry" in payload and isinstance(payload["telemetry"], dict):
            for k in ("poll_hz", "stream_hz"):
                if k in payload["telemetry"]:
                    setattr(app_cfg.telemetry, k, int(payload["telemetry"][k]))
        if "ai" in payload and isinstance(payload["ai"], dict):
            if "model" in payload["ai"]:
                app_cfg.ai.model = str(payload["ai"]["model"])
                runtime.engineer.cfg.model = app_cfg.ai.model
        if "voice" in payload and isinstance(payload["voice"], dict):
            for k in ("enabled", "pitwall_readout", "speak_on_straights_only"):
                if k in payload["voice"]:
                    setattr(app_cfg.voice, k, bool(payload["voice"][k]))
            runtime.engineer.speak_on_straights_only = app_cfg.voice.speak_on_straights_only
        if "ptt" in payload and isinstance(payload["ptt"], dict):
            if "keyboard_key" in payload["ptt"]:
                app_cfg.ptt.keyboard_key = str(payload["ptt"]["keyboard_key"])
            if "gamepad_button" in payload["ptt"]:
                app_cfg.ptt.gamepad_button = str(payload["ptt"]["gamepad_button"])
        if "vision" in payload and isinstance(payload["vision"], dict):
            runtime.vision.update_config(payload["vision"], frame=runtime.latest_frame)
            app_cfg.vision = runtime.vision.config

        cfg_out = Path("config.toml")
        dump_data = {
            "telemetry": app_cfg.telemetry.model_dump(),
            "ai": app_cfg.ai.model_dump(),
            "voice": app_cfg.voice.model_dump(),
            "ptt": app_cfg.ptt.model_dump(),
            "vision": app_cfg.vision.model_dump(),
            "server": app_cfg.server.model_dump(),
        }
        cfg_out.write_bytes(tomli_w.dumps(dump_data).encode("utf-8"))
        return {"ok": True, "saved_to": str(cfg_out.resolve()), "config": dump_data}

    @app.get("/api/sessions/{session_id}/radio")
    async def session_radio(session_id: str) -> list[dict]:
        return [e.model_dump() for e in runtime.store.get_radio_history(session_id)]

    @app.post("/api/radio/ask")
    async def ask_radio(req: RadioAskRequest) -> dict[str, Any]:
        ev = await runtime.handle_driver_question(req.question)
        return ev.model_dump()

    @app.post("/api/voice/config")
    async def update_voice_config(patch: VoiceConfigPatch) -> dict[str, Any]:
        if patch.enabled is not None:
            app_cfg.voice.enabled = patch.enabled
        if patch.pitwall_readout is not None:
            app_cfg.voice.pitwall_readout = patch.pitwall_readout
        if patch.speak_on_straights_only is not None:
            app_cfg.voice.speak_on_straights_only = patch.speak_on_straights_only
            runtime.engineer.speak_on_straights_only = patch.speak_on_straights_only
        return runtime.voice.status()

    @app.post("/api/voice/speak")
    async def speak_text(req: VoiceSpeakRequest) -> dict[str, Any]:
        ok = await runtime.voice.speak(req.text)
        return {"ok": ok, "voice": runtime.voice.status()}

    @app.post("/api/chat")
    async def debrief_chat(req: DebriefChatRequest) -> dict[str, Any]:
        sid = req.session_id or runtime.session_id
        is_historical = bool(req.session_id and req.session_id != runtime.session_id)
        laps = runtime.store.get_session_laps(sid) if sid else runtime.completed_laps
        latest_corners = laps[-1].corners if laps else (runtime.latest_corners if not is_historical else [])
        vis_hist = (
            runtime.store.get_vision_observations(sid, limit=5)
            if (is_historical and sid)
            else runtime.vision.get_history(limit=5)
        )
        ctx = runtime.engineer.build_live_context(
            None if is_historical else runtime.latest_frame,
            StrategyState() if is_historical else runtime.strategy_state,
            laps,
            latest_corners,
            rivals=None if is_historical else runtime.rivals_summary,
            conditions=None if is_historical else runtime.conditions_state,
            vision_history=vis_hist,
        )
        history = [{"role": m.role, "content": m.content} for m in req.messages]
        reply, used_ollama = await runtime.engineer.debrief_chat(history, ctx)
        return {"reply": reply, "used_ollama": used_ollama, "session_id": sid}

    @app.websocket("/ws/live")
    async def ws_live(websocket: WebSocket) -> None:
        await websocket.accept()
        runtime._clients.add(websocket)
        try:
            await websocket.send_json(
                {
                    **runtime.snapshot_payload(),
                    "radio_events": [e.model_dump() for e in runtime.radio_events],
                    "vision_history": [v.model_dump() for v in runtime.vision.get_history(limit=20)],
                }
            )
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            runtime._clients.discard(websocket)
        except Exception:
            runtime._clients.discard(websocket)

    frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (frontend_dist / "index.html").exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        dist_root = frontend_dist.resolve()

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            candidate = (frontend_dist / full_path).resolve()
            if full_path and candidate.is_relative_to(dist_root) and candidate.exists() and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return app
