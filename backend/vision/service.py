from __future__ import annotations

import asyncio
import time
import uuid
from collections import deque
from typing import Any, Literal

from backend.telemetry.models import (
    CornerDefinition,
    RivalsSummary,
    SessionConditions,
    TelemetryFrame,
    VisionAnalyzeResponse,
    VisionAuditEntry,
    VisionConfig,
    VisionEvaluation,
    VisionGuardResult,
    VisionStatus,
    VisionTelemetryContext,
)
from backend.vision.capture import CaptureBackend
from backend.vision.vlm_client import VisionClient
from backend.vision.window_guard import WindowGuard

_LINE_RATINGS = {"optimal", "slightly_off", "wide", "early_apex", "late_apex", "straight", "unknown"}
_APEX_VERDICTS = {"early", "hit", "late", "missed", "straight", "unknown"}
_TRACK_LIMITS = {"clean", "borderline", "off_track", "unknown"}
_LIGHTING_VALS = {"bright_day", "overcast", "low_sun", "dim", "unknown"}
_VISIBILITY_VALS = {"clear", "glare", "hazy", "unknown"}


class VisionCoachingService:
    """
    Coordinates fail-closed RaceRoom-only window verification, thread-offloaded capture,
    telemetry fusion, and serialized local Ollama VLM inference (passive & active).
    """

    def __init__(
        self,
        config: VisionConfig,
        window_guard: WindowGuard,
        capture_backend: CaptureBackend,
        vision_client: VisionClient,
        ollama_lock: asyncio.Lock | None = None,
    ) -> None:
        self.config = config
        self.window_guard = window_guard
        self.capture_backend = capture_backend
        self.vision_client = vision_client
        self.ollama_lock = ollama_lock or asyncio.Lock()

        self._analyze_lock = asyncio.Lock()
        self._config_gen = 0
        self._analyzing = False
        self._ollama_online = False
        self._model_supports_vision: bool | None = None
        self._available_models: list[str] = []
        self._last_capture_at: float | None = None
        self._last_passive_attempt_at: float = 0.0
        self._last_error: str | None = None
        self._history: deque[VisionEvaluation] = deque(maxlen=40)
        self._audit_log: deque[VisionAuditEntry] = deque(maxlen=40)

    def clear_history(self) -> None:
        self._history.clear()

    def _record_audit(
        self,
        trigger: Literal["passive", "manual", "radio"],
        allowed: bool,
        state: str,
        reason: str,
        verified_process: str | None = None,
        latency_ms: int | None = None,
    ) -> None:
        self._audit_log.append(
            VisionAuditEntry(
                timestamp=time.time(),
                trigger=trigger,
                allowed=allowed,
                state=state,  # type: ignore[arg-type]
                reason=reason,
                verified_process=verified_process,
                latency_ms=latency_ms,
            )
        )

    def get_status(self, frame: TelemetryFrame | None = None) -> VisionStatus:
        guard = self.window_guard.check(self.config)
        state = guard.state
        reason = guard.reason
        allowed = guard.allowed

        if allowed and frame is not None:
            if frame.in_menus:
                allowed = False
                state = "paused_in_menus"
                reason = "RaceRoom is in menus"
            elif frame.paused:
                allowed = False
                state = "paused_not_driving"
                reason = "RaceRoom is paused"

        vision_ready = bool(self._ollama_online and self._model_supports_vision)
        return VisionStatus(
            guard_state=state,
            guard_reason=reason,
            capture_allowed=allowed,
            verified_process=guard.verified_process,
            analyzing=self._analyzing,
            ollama_online=self._ollama_online,
            ollama_vision_ready=vision_ready,
            model_supports_vision=self._model_supports_vision,
            available_vision_models=list(self._available_models),
            last_capture_at=self._last_capture_at,
            last_error=self._last_error,
            audit_log=list(self._audit_log),
            config=self.config,
        )

    async def refresh_model_status(self, frame: TelemetryFrame | None = None) -> VisionStatus:
        chk = await self.vision_client.check_model(self.config.model)
        self._ollama_online = chk.ollama_online
        self._model_supports_vision = chk.supports_vision
        self._available_models = chk.available_vision_models
        if chk.error:
            self._last_error = chk.error
        elif chk.supports_vision:
            self._last_error = None
        return self.get_status(frame)

    def update_config(self, patch: dict[str, Any], frame: TelemetryFrame | None = None) -> VisionStatus:
        merged = self.config.model_dump()
        merged.update({k: v for k, v in patch.items() if v is not None})
        new_cfg = VisionConfig.model_validate(merged)
        if not new_cfg.enabled and self.config.enabled:
            self._config_gen += 1
            self._last_error = None
        self.config = new_cfg
        return self.get_status(frame)

    def get_history(self, limit: int = 20) -> list[VisionEvaluation]:
        if limit <= 0:
            return []
        items = list(self._history)
        return list(reversed(items[-limit:]))

    def _build_prompt_context(
        self,
        frame: TelemetryFrame | None,
        corner: CornerDefinition | None,
        rivals: RivalsSummary | None,
        conditions: SessionConditions | None,
    ) -> tuple[dict[str, Any], VisionTelemetryContext]:
        if frame is None:
            return {}, VisionTelemetryContext()
        off_wheels = conditions.off_track_wheels if conditions else 0
        t_ctx = VisionTelemetryContext(
            speed_kph=round(frame.car_speed_kph, 1),
            throttle=round(frame.throttle, 2),
            brake=round(frame.brake, 2),
            steer=round(frame.steer_input, 2),
            gear=frame.gear,
            delta_vs_best_s=round(frame.time_delta_best, 3),
            lat_g=round(frame.lat_g, 2),
            abs_active=frame.abs_active,
            tc_active=frame.tc_active,
            off_track_wheels=off_wheels,
        )
        prompt_ctx: dict[str, Any] = {
            "track": frame.track_name,
            "car": frame.car_name,
            "lap": frame.lap_number,
            "lap_distance_m": round(frame.lap_distance, 1),
            "corner": corner.model_dump() if corner else None,
            "telemetry": t_ctx.model_dump(),
            "nearby_traffic_count": len(rivals.nearby_traffic) if rivals else 0,
            "flags": {"yellow": frame.yellow_flag, "blue": frame.blue_flag},
        }
        return prompt_ctx, t_ctx

    async def analyze_now(
        self,
        frame: TelemetryFrame | None,
        corner: CornerDefinition | None = None,
        rivals: RivalsSummary | None = None,
        conditions: SessionConditions | None = None,
        question: str | None = None,
        trigger: Literal["manual", "radio", "passive"] = "manual",
    ) -> VisionAnalyzeResponse:
        guard: VisionGuardResult = self.window_guard.check(self.config)
        if not guard.allowed:
            self._record_audit(trigger, False, guard.state, guard.reason, guard.verified_process)
            return VisionAnalyzeResponse(ok=False, skipped_reason=guard.reason, status=self.get_status(frame))

        if frame is not None and (frame.in_menus or frame.paused or frame.game_in_replay or frame.in_garage):
            reason = "Skipped capture while RaceRoom is paused or in menus"
            state = "paused_in_menus" if frame.in_menus else "paused_not_driving"
            self._record_audit(trigger, False, state, reason, guard.verified_process)
            return VisionAnalyzeResponse(ok=False, skipped_reason=reason, status=self.get_status(frame))

        if trigger == "passive" and frame is not None:
            if frame.in_pitlane:
                reason = "Skipped passive capture in pitlane"
                self._record_audit(trigger, False, "paused_not_driving", reason, guard.verified_process)
                return VisionAnalyzeResponse(ok=False, skipped_reason=reason, status=self.get_status(frame))
            if self.config.passive_on_track_only and frame.car_speed_kph < self.config.min_speed_kph:
                reason = f"Speed below {self.config.min_speed_kph:.0f} km/h threshold"
                self._record_audit(trigger, False, "paused_not_driving", reason, guard.verified_process)
                return VisionAnalyzeResponse(ok=False, skipped_reason=reason, status=self.get_status(frame))

        if self._analyze_lock.locked():
            return VisionAnalyzeResponse(ok=False, skipped_reason="Analysis already in progress", status=self.get_status(frame))

        async with self._analyze_lock:
            gen_at_start = self._config_gen
            cfg_snapshot = self.config
            self._analyzing = True
            t0 = time.perf_counter()
            try:
                outcome = await asyncio.to_thread(
                    self.capture_backend.capture_window,
                    guard,
                    cfg_snapshot,
                    self.window_guard,
                    bool(frame.game_using_vr) if frame else False,
                )
                if not self.config.enabled or self._config_gen != gen_at_start:
                    return VisionAnalyzeResponse(ok=False, skipped_reason="Vision disabled during capture", status=self.get_status(frame))

                if not outcome.ok or not outcome.jpeg_bytes:
                    err_state = outcome.error_state or "capture_failed"
                    self._last_error = outcome.reason
                    self._record_audit(trigger, False, err_state, outcome.reason, guard.verified_process)
                    return VisionAnalyzeResponse(ok=False, skipped_reason=outcome.reason, status=self.get_status(frame))

                self._last_capture_at = time.time()
                prompt_ctx, t_ctx = self._build_prompt_context(frame, corner, rivals, conditions)

                async with self.ollama_lock:
                    vlm_out = await self.vision_client.analyze_frame(
                        outcome.jpeg_bytes,
                        prompt_ctx,
                        cfg_snapshot.model,
                        cfg_snapshot,
                        question=question,
                    )

                if not self.config.enabled or self._config_gen != gen_at_start:
                    return VisionAnalyzeResponse(ok=False, skipped_reason="Vision disabled during inference", status=self.get_status(frame))

                latency_ms = int((time.perf_counter() - t0) * 1000)
                if not vlm_out.ok:
                    self._last_error = vlm_out.error or "VLM inference failed"
                    self._record_audit(trigger, True, "active_raceroom", self._last_error, guard.verified_process, latency_ms)
                    return VisionAnalyzeResponse(ok=False, skipped_reason=self._last_error, status=self.get_status(frame))

                d = vlm_out.data if isinstance(vlm_out.data, dict) else {}
                raw_score = d.get("driving_score")
                score = max(0, min(100, int(raw_score))) if isinstance(raw_score, (int, float)) else None
                raw_conf = d.get("confidence")
                conf = max(0.0, min(1.0, float(raw_conf))) if isinstance(raw_conf, (int, float)) else 0.7

                line_rating = str(d.get("driving_line_rating") or "unknown")
                apex_v = str(d.get("apex_verdict") or "unknown")
                tl_status = str(d.get("track_limits_status") or "unknown")
                vis_light = str(d.get("visual_lighting") or "unknown")
                vis_vis = str(d.get("visual_visibility") or "unknown")

                ev = VisionEvaluation(
                    id=str(uuid.uuid4()),
                    timestamp=time.time(),
                    trigger=trigger,
                    lap_number=frame.lap_number if frame else 1,
                    lap_distance_m=frame.lap_distance if frame else 0.0,
                    corner_name=corner.name if corner else None,
                    driving_score=score,
                    driving_line_rating=line_rating if line_rating in _LINE_RATINGS else "unknown",
                    apex_verdict=apex_v if apex_v in _APEX_VERDICTS else "unknown",
                    entry_line=str(d.get("entry_line") or ""),
                    apex_note=str(d.get("apex_note") or ""),
                    exit_usage=str(d.get("exit_usage") or ""),
                    curb_usage=str(d.get("curb_usage") or ""),
                    track_limits_status=tl_status if tl_status in _TRACK_LIMITS else "unknown",
                    track_limits_note=str(d.get("track_limits_note") or ""),
                    traffic_assessment=str(d.get("traffic_assessment") or ""),
                    consistency_note=str(d.get("consistency_note") or ""),
                    coaching_tip=str(d.get("coaching_tip") or ""),
                    visual_lighting=vis_light if vis_light in _LIGHTING_VALS else "unknown",
                    visual_visibility=vis_vis if vis_vis in _VISIBILITY_VALS else "unknown",
                    observed_conditions=str(d["observed_conditions"]) if d.get("observed_conditions") is not None else None,
                    confidence=conf,
                    telemetry_context=t_ctx,
                    model=cfg_snapshot.model,
                    latency_ms=latency_ms,
                    verified_process=guard.verified_process or "RRRE64.exe",
                )
                self._last_error = None
                self._history.append(ev)
                self._record_audit(trigger, True, "active_raceroom", "ok", guard.verified_process, latency_ms)
                return VisionAnalyzeResponse(ok=True, evaluation=ev, status=self.get_status(frame))
            except Exception as exc:
                self._last_error = str(exc)
                return VisionAnalyzeResponse(ok=False, skipped_reason=self._last_error, status=self.get_status(frame))
            finally:
                self._analyzing = False

    async def run_passive_step(
        self,
        frame: TelemetryFrame | None,
        corner: CornerDefinition | None = None,
        rivals: RivalsSummary | None = None,
        conditions: SessionConditions | None = None,
    ) -> VisionEvaluation | None:
        if not self.config.enabled or not self.config.passive_enabled:
            return None
        now = time.time()
        if now - self._last_passive_attempt_at < self.config.passive_interval_s:
            return None
        self._last_passive_attempt_at = now
        res = await self.analyze_now(frame, corner=corner, rivals=rivals, conditions=conditions, trigger="passive")
        return res.evaluation if res.ok else None
