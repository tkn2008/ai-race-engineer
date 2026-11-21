from __future__ import annotations

import asyncio
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.ai.engineer import EngineerOrchestrator
from backend.analysis.corner_detector import (
    analyze_corner_metrics,
    detect_corners,
    generate_coaching_tips,
)
from backend.analysis.strategy_engine import StrategyEngine
from backend.config import AppConfig, load_config
from backend.telemetry.models import (
    CornerDefinition,
    CornerMetrics,
    DistanceSample,
    LapSummary,
    RadioEvent,
    RadioPriority,
    StrategyState,
    TelemetryFrame,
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


class RaceEngineerRuntime:
    def __init__(self, cfg: AppConfig, source: TelemetrySource | None = None) -> None:
        self.cfg = cfg
        self.store = SessionStore(cfg.telemetry.data_dir)
        self.strategy = StrategyEngine()
        self.engineer = EngineerOrchestrator(cfg.ai, speak_on_straights_only=cfg.voice.speak_on_straights_only)
        self.voice = LocalVoiceEngine(cfg.voice)
        self.source = source or self._build_source()

        self.session_id: str | None = None
        self.latest_frame: TelemetryFrame | None = None
        self.strategy_state = StrategyState()
        self.corners: list[CornerDefinition] = []
        self.ref_lap_number: int | None = None
        self.ref_samples: list[DistanceSample] = []
        self.ref_corner_metrics: dict[int, CornerMetrics] = {}
        self.completed_laps: list[LapSummary] = []
        self.latest_corners: list[CornerMetrics] = []
        self.radio_events: list[RadioEvent] = []
        self.track_path: list[dict[str, float]] = []
        self.ptt_active = False

        self._current_lap: int | None = None
        self._current_lap_frames: list[TelemetryFrame] = []
        self._lap_start_fuel: float | None = None
        self._clients: set[WebSocket] = set()
        self._running = False
        self._telemetry_task: asyncio.Task | None = None
        self._ptt_listener: PTTListener | None = None

    def _build_source(self) -> TelemetrySource:
        if self.cfg.telemetry.source == "replay":
            if self.cfg.telemetry.replay_file:
                return JsonlReplaySource(self.cfg.telemetry.replay_file, loop=True)
            return SyntheticRaceRoomSimulator(dt=1.0 / max(10, self.cfg.telemetry.poll_hz), real_time=False)
        return R3ESharedMemorySource()

    async def start(self) -> None:
        self._running = True
        await self.engineer.check_ollama()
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
        if self._telemetry_task:
            self._telemetry_task.cancel()
            try:
                await self._telemetry_task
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

    def _ensure_session(self, frame: TelemetryFrame) -> None:
        if self.session_id is not None:
            return
        self.session_id = f"r3e_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        self.store.create_session(
            session_id=self.session_id,
            created_at=time.time(),
            track_name=frame.track_name,
            layout_name=frame.layout_name,
            car_name=frame.car_name,
            session_type=frame.session_type,
            track_length=frame.track_length,
        )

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

    def process_frame(self, frame: TelemetryFrame) -> RadioEvent | None:
        """Process a single telemetry frame synchronously (also used directly in unit tests)."""
        self._ensure_session(frame)
        self.latest_frame = frame

        if self._current_lap is None:
            self._current_lap = frame.lap_number
            self._lap_start_fuel = frame.fuel_left

        if frame.lap_number > self._current_lap:
            self._finalize_lap(self._current_lap, frame.lap_time_previous, frame)
            self._current_lap = frame.lap_number
            self._current_lap_frames = []
            self._lap_start_fuel = frame.fuel_left

        self._current_lap_frames.append(frame)

        strategy_state, alerts = self.strategy.update(frame)
        self.strategy_state = strategy_state
        if alerts:
            self.engineer.enqueue_alerts(alerts, [])

        ready_event = self.engineer.pop_ready_callout(frame)
        if ready_event is not None:
            self._record_radio(ready_event)
        return ready_event

    def _record_radio(self, event: RadioEvent) -> None:
        self.radio_events.append(event)
        self.radio_events = self.radio_events[-60:]
        if self.session_id:
            self.store.save_radio_event(self.session_id, event)

    async def handle_driver_question(self, question: str) -> RadioEvent:
        lap_num = self.latest_frame.lap_number if self.latest_frame else 1
        driver_ev = RadioEvent(
            id=str(uuid.uuid4()),
            timestamp=time.time(),
            speaker="driver",
            priority=RadioPriority.CHAT,
            text=question,
            lap_number=lap_num,
        )
        self._record_radio(driver_ev)
        await self._broadcast({"type": "radio", "event": driver_ev.model_dump()})

        ctx = self.engineer.build_live_context(
            self.latest_frame,
            self.strategy_state,
            self.completed_laps,
            self.latest_corners,
        )
        reply_text = await self.engineer.answer_driver_radio(question, ctx)
        eng_ev = RadioEvent(
            id=str(uuid.uuid4()),
            timestamp=time.time(),
            speaker="engineer",
            priority=RadioPriority.TACTICAL,
            text=reply_text,
            lap_number=lap_num,
        )
        self._record_radio(eng_ev)
        await self._broadcast({"type": "radio", "event": eng_ev.model_dump()})
        asyncio.create_task(self.voice.speak(reply_text))
        return eng_ev

    async def _telemetry_loop(self) -> None:
        poll_interval = 1.0 / max(10, self.cfg.telemetry.poll_hz)
        stream_every = max(1, self.cfg.telemetry.poll_hz // max(1, self.cfg.telemetry.stream_hz))
        tick = 0
        while self._running:
            frame = self.source.read_frame()
            if frame is not None:
                radio_ev = self.process_frame(frame)
                if radio_ev is not None:
                    await self._broadcast({"type": "radio", "event": radio_ev.model_dump()})
                    asyncio.create_task(self.voice.speak(radio_ev.text))
                if tick % stream_every == 0:
                    await self._broadcast(self.snapshot_payload())
                tick += 1
            await asyncio.sleep(poll_interval)

    def snapshot_payload(self) -> dict[str, Any]:
        return {
            "type": "telemetry",
            "session_id": self.session_id,
            "source_status": self.source.status_info(),
            "frame": self.latest_frame.model_dump() if self.latest_frame else None,
            "strategy": self.strategy_state.model_dump(),
            "corners": [c.model_dump() for c in self.corners],
            "latest_corners": [c.model_dump() for c in self.latest_corners],
            "completed_laps": [l.model_dump() for l in self.completed_laps[-10:]],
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


def create_app(cfg: AppConfig | None = None, source: TelemetrySource | None = None) -> FastAPI:
    app_cfg = cfg or load_config()
    runtime = RaceEngineerRuntime(app_cfg, source=source)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = runtime
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()

    app = FastAPI(title="AI Race Engineer (RaceRoom)", version="0.1.0", lifespan=lifespan)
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
        return {
            "ok": True,
            "session_id": runtime.session_id,
            "telemetry": runtime.source.status_info(),
            "ollama": {"online": ollama_ok, "model": app_cfg.ai.model, "url": app_cfg.ai.ollama_url},
            "voice": runtime.voice.status(),
        }

    @app.get("/api/state")
    async def state() -> dict[str, Any]:
        snap = runtime.snapshot_payload()
        snap["radio_events"] = [e.model_dump() for e in runtime.radio_events]
        return snap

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
        return {
            "session_id": session_id,
            "lap_number": lap_number,
            "reference_lap_number": best_lap.lap_number if best_lap else None,
            "samples": [s.model_dump() for s in samples],
            "reference_samples": [s.model_dump() for s in ref_samples] if ref_samples else [],
        }

    @app.get("/api/sessions/{session_id}/radio")
    async def session_radio(session_id: str) -> list[dict]:
        return [e.model_dump() for e in runtime.store.get_radio_history(session_id)]

    @app.post("/api/radio/ask")
    async def ask_radio(req: RadioAskRequest) -> dict[str, Any]:
        ev = await runtime.handle_driver_question(req.question)
        return ev.model_dump()

    @app.post("/api/chat")
    async def debrief_chat(req: DebriefChatRequest) -> dict[str, Any]:
        sid = req.session_id or runtime.session_id
        laps = runtime.store.get_session_laps(sid) if sid else runtime.completed_laps
        latest_corners = laps[-1].corners if laps else runtime.latest_corners
        ctx = runtime.engineer.build_live_context(
            runtime.latest_frame,
            runtime.strategy_state,
            laps,
            latest_corners,
        )
        history = [{"role": m.role, "content": m.content} for m in req.messages]
        reply, used_ollama = await runtime.engineer.debrief_chat(history, ctx)
        return {"reply": reply, "used_ollama": used_ollama, "session_id": sid}

    @app.websocket("/ws/live")
    async def ws_live(websocket: WebSocket) -> None:
        await websocket.accept()
        runtime._clients.add(websocket)
        try:
            await websocket.send_json({**runtime.snapshot_payload(), "radio_events": [e.model_dump() for e in runtime.radio_events]})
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

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            candidate = frontend_dist / full_path
            if full_path and candidate.exists() and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return app
