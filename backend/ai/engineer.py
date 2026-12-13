from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections import deque
from typing import Any

import httpx

from backend.analysis.strategy_engine import StrategyAlert
from backend.config import AIConfig
from backend.telemetry.models import (
    CornerMetrics,
    LapSummary,
    RadioCategory,
    RadioEvent,
    RadioPriority,
    RivalsSummary,
    SessionConditions,
    StrategyState,
    TelemetryFrame,
    VisionEvaluation,
)

LIVE_RADIO_SYSTEM_PROMPT = """You are an F1/GT3 race engineer speaking over pit-wall radio to your driver on track in RaceRoom.
Rules:
1. Be ultra-concise (1 to 2 short spoken sentences max). No markdown, no bullet points, no filler.
2. Answer strictly from the provided JSON telemetry, rivals, conditions, and vision context. Never invent numbers or weather sensors.
3. Note: RaceRoom $R3E v3.6 has no native weather/rain/air-temp sensors (use thermal/surface proxies and vision lighting cues when available).
4. Prioritize actionable calls: braking points, racing line/apex/exit, fuel laps left, tire temp/wear, rival gaps/closing rates, flags, and push/conserve/box calls."""

DEBRIEF_SYSTEM_PROMPT = """You are an expert motorsport performance & race strategy engineer conducting a post-stint debrief.
Analyze the provided session JSON (lap times, corner-by-corner deltas vs PB, braking points, lockups/wheelspin, fuel burn, tire temps/wear, rivals & traffic, track/flag conditions, and any vision driving-line observations).
Note honestly that RaceRoom $R3E v3.6 has no native weather sensors; rely on tire thermal/surface proxies and vision cues when present.
Give clear, structured, actionable feedback:
- Top time-loss corners and exact technique / racing-line fixes
- Stint pace, tire thermal/wear management, and fuel strategy observations
- Rival battles, traffic, and practical adjustments for the next stint."""

_VISION_INTENT_KEYWORDS = (
    "my line",
    "racing line",
    "driving line",
    "apex",
    "curb",
    "kerb",
    "track limit",
    "look at",
    "see my",
    "screen",
    "entry line",
    "exit line",
)


def has_vision_intent(question: str) -> bool:
    q = question.lower()
    return any(kw in q for kw in _VISION_INTENT_KEYWORDS)


def _infer_alert_category(key: str) -> RadioCategory:
    if key.startswith("rival_"):
        return "rival"
    if key.startswith(("cond_", "flatspot_", "off_track_", "car_damage", "pit_window_", "active_penalty", "yellow_flag")):
        return "conditions"
    if key.startswith("vision_"):
        return "vision"
    if key.startswith("coach_"):
        return "coaching"
    return "strategy"


class EngineerOrchestrator:
    """
    Coordinates proactive straightaway-aware radio alerts (with CRITICAL priority bypass),
    live two-way PTT radio Q&A, and post-stint conversational debriefing via local Ollama.
    """

    def __init__(
        self,
        ai_config: AIConfig,
        speak_on_straights_only: bool = True,
        ollama_lock: asyncio.Lock | None = None,
    ) -> None:
        self.cfg = ai_config
        self.speak_on_straights_only = speak_on_straights_only
        self.ollama_lock = ollama_lock or asyncio.Lock()
        self._cooldowns: dict[str, float] = {}
        self._pending_straight_queue: deque[tuple[str, RadioPriority, RadioCategory]] = deque(maxlen=10)
        self._ollama_online: bool | None = None

    async def check_ollama(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                r = await client.get(f"{self.cfg.ollama_url}/api/tags")
                self._ollama_online = r.status_code == 200
        except Exception:
            self._ollama_online = False
        return bool(self._ollama_online)

    def build_live_context(
        self,
        frame: TelemetryFrame | None,
        strategy: StrategyState,
        recent_laps: list[LapSummary],
        latest_corners: list[CornerMetrics],
        rivals: RivalsSummary | None = None,
        conditions: SessionConditions | None = None,
        vision_history: list[VisionEvaluation] | None = None,
    ) -> dict[str, Any]:
        ctx: dict[str, Any] = {
            "strategy": {
                "mode": strategy.mode.value,
                "headline": strategy.headline,
                "fuel_left_l": round(strategy.fuel_left_l, 2),
                "fuel_per_lap_l": round(strategy.fuel_per_lap_l, 2),
                "laps_remaining_on_fuel": round(strategy.laps_remaining_on_fuel, 1),
                "fuel_save_target_l_per_lap": round(strategy.fuel_save_target_l_per_lap, 2),
                "tire_wear_pct": {k: round(v, 1) for k, v in strategy.tire_wear_pct.model_dump().items()},
                "tire_temp_status": strategy.tire_temp_status,
                "gap_front_s": round(strategy.gap_front_s, 2) if strategy.gap_front_s is not None else None,
                "gap_behind_s": round(strategy.gap_behind_s, 2) if strategy.gap_behind_s is not None else None,
            },
            "recent_laps": [
                {
                    "lap": l.lap_number,
                    "time_s": round(l.lap_time_s, 3),
                    "valid": l.valid,
                    "is_best": l.is_best,
                }
                for l in recent_laps[-5:]
            ],
            "worst_corners_latest_lap": [
                {
                    "corner": c.name,
                    "delta_s": round(c.delta_vs_best_s, 3),
                    "brake_diff_m": round(c.brake_point_diff_m, 1) if c.brake_point_diff_m is not None else None,
                    "min_speed_kph": round(c.min_speed_kph, 1),
                    "min_speed_diff_kph": round(c.min_speed_diff_kph, 1),
                    "lockup": c.front_lockup,
                    "wheelspin": c.rear_wheelspin,
                }
                for c in sorted(latest_corners, key=lambda x: x.delta_vs_best_s, reverse=True)[:3]
            ],
        }
        if frame is not None:
            ctx["live"] = {
                "track": frame.track_name,
                "car": frame.car_name,
                "lap": frame.lap_number,
                "position": f"P{frame.position}/{frame.num_cars}",
                "speed_kph": round(frame.car_speed_kph, 1),
                "tire_temps_c": {k: round(v, 1) for k, v in frame.tire_temp_center.model_dump().items()},
            }
        if rivals is not None:
            ctx["rivals"] = {
                "battle_status": rivals.battle_status,
                "battle_headline": rivals.battle_headline,
                "gap_to_leader_s": round(rivals.gap_to_leader_s, 2) if rivals.gap_to_leader_s is not None else None,
                "car_ahead": (
                    {
                        "name": rivals.car_ahead.driver_name,
                        "pos": rivals.car_ahead.position,
                        "gap_s": round(rivals.car_ahead.gap_to_player_s, 2) if rivals.car_ahead.gap_to_player_s is not None else None,
                        "closing_rate_s_per_lap": (
                            round(rivals.car_ahead.closing_rate_s_per_lap, 2)
                            if rivals.car_ahead.closing_rate_s_per_lap is not None
                            else None
                        ),
                        "compound": rivals.car_ahead.tire_compound_front,
                    }
                    if rivals.car_ahead
                    else None
                ),
                "car_behind": (
                    {
                        "name": rivals.car_behind.driver_name,
                        "pos": rivals.car_behind.position,
                        "gap_s": round(rivals.car_behind.gap_to_player_s, 2) if rivals.car_behind.gap_to_player_s is not None else None,
                        "closing_rate_s_per_lap": (
                            round(rivals.car_behind.closing_rate_s_per_lap, 2)
                            if rivals.car_behind.closing_rate_s_per_lap is not None
                            else None
                        ),
                    }
                    if rivals.car_behind
                    else None
                ),
                "nearby_traffic": len(rivals.nearby_traffic),
            }
        if conditions is not None:
            ctx["conditions"] = {
                "session_type": conditions.session_type,
                "session_phase": conditions.session_phase,
                "pit_window": conditions.pit_window_status,
                "flags": {
                    "yellow": conditions.flags.yellow,
                    "blue": conditions.flags.blue,
                    "black": conditions.flags.black,
                    "sector_yellows": conditions.flags.sector_yellows,
                },
                "off_track_wheels": conditions.off_track_wheels,
                "active_penalty": conditions.active_penalty,
                "damage_pct": conditions.damage_pct,
                "weather": {
                    "telemetry_weather_available": conditions.weather.telemetry_weather_available,
                    "thermal_proxy_summary": conditions.weather.thermal_proxy_summary,
                    "vision_lighting": conditions.weather.vision_lighting,
                    "vision_visibility": conditions.weather.vision_visibility,
                    "vision_surface_cue": conditions.weather.vision_surface_cue,
                    "provenance": conditions.weather.provenance,
                },
            }
        if vision_history:
            ctx["vision"] = [
                {
                    "lap": v.lap_number,
                    "corner": v.corner_name,
                    "score": v.driving_score,
                    "line": v.driving_line_rating,
                    "apex": v.apex_verdict,
                    "track_limits": v.track_limits_status,
                    "tip": v.coaching_tip,
                }
                for v in vision_history[:3]
            ]
        return ctx

    def reset(self) -> None:
        self._cooldowns.clear()
        self._pending_straight_queue.clear()

    def enqueue_alerts(self, alerts: list[StrategyAlert], coaching_tips: list[str], now: float | None = None) -> None:
        ts = now if now is not None else time.time()
        for a in alerts:
            cooldown = 18.0 if a.priority == RadioPriority.CRITICAL else 40.0
            if ts - self._cooldowns.get(a.key, 0.0) >= cooldown:
                self._cooldowns[a.key] = ts
                self._pending_straight_queue.append((a.message, a.priority, _infer_alert_category(a.key)))

        for idx, tip in enumerate(coaching_tips):
            key = f"coach_{idx}_{tip.split(' ')[0]}"
            if ts - self._cooldowns.get(key, 0.0) >= 55.0:
                self._cooldowns[key] = ts
                self._pending_straight_queue.append((tip, RadioPriority.COACHING, "coaching"))

    def pop_ready_callout(self, frame: TelemetryFrame) -> RadioEvent | None:
        """Pop CRITICAL alerts immediately even behind non-critical queued items; gate others to straights."""
        if not self._pending_straight_queue:
            return None

        # Check if any CRITICAL alert is queued anywhere in the deque (prevents starvation mid-corner)
        for idx, (msg, prio, cat) in enumerate(self._pending_straight_queue):
            if prio == RadioPriority.CRITICAL:
                del self._pending_straight_queue[idx]
                return RadioEvent(
                    id=str(uuid.uuid4()),
                    timestamp=time.time(),
                    speaker="engineer",
                    priority=prio,
                    category=cat,
                    text=msg,
                    lap_number=frame.lap_number,
                )

        on_straight = abs(frame.lat_g) < 0.35 and frame.brake < 0.10 and frame.car_speed_kph > 65.0
        if not self.speak_on_straights_only or on_straight:
            msg, prio, cat = self._pending_straight_queue.popleft()
            return RadioEvent(
                id=str(uuid.uuid4()),
                timestamp=time.time(),
                speaker="engineer",
                priority=prio,
                category=cat,
                text=msg,
                lap_number=frame.lap_number,
            )
        return None

    def _deterministic_fallback_answer(self, question: str, ctx: dict[str, Any]) -> str:
        q = question.lower()
        strat = ctx.get("strategy", {})
        live = ctx.get("live", {})
        corners = ctx.get("worst_corners_latest_lap", [])
        rivals = ctx.get("rivals", {})
        cond = ctx.get("conditions", {})
        vision = ctx.get("vision", [])

        if has_vision_intent(q) and vision:
            v = vision[0]
            return f"Line score {v.get('score', '--')}/100 ({v.get('line', 'unknown')}, apex {v.get('apex', 'unknown')}): {v.get('tip', '')}"
        if any(w in q for w in ("rival", "ahead", "behind", "gap", "leader", "traffic", "position")):
            ca = rivals.get("car_ahead")
            cb = rivals.get("car_behind")
            parts = []
            if ca:
                parts.append(f"Ahead is P{ca['pos']} {ca['name']} at {abs(ca['gap_s']):.2f}s" if ca.get("gap_s") is not None else f"Ahead is P{ca['pos']} {ca['name']}")
            if cb:
                parts.append(f"behind is P{cb['pos']} {cb['name']} at {abs(cb['gap_s']):.2f}s" if cb.get("gap_s") is not None else f"behind is P{cb['pos']} {cb['name']}")
            if parts:
                return ", ".join(parts) + f". Status: {rivals.get('battle_status', 'clear')}."
        if any(w in q for w in ("damage", "aero", "suspension", "engine", "transmission")):
            dmg = cond.get("damage_pct", {})
            active = [f"{k}: {v:.0f}%" for k, v in dmg.items() if v is not None and v > 0.5]
            return "Damage report: " + (", ".join(active) if active else "No car damage detected.")
        if any(w in q for w in ("flag", "yellow", "blue", "black", "penalty")):
            flags = cond.get("flags", {})
            if flags.get("yellow"):
                return "Yellow flag active on track, no overtaking."
            if flags.get("blue"):
                return "Blue flag active, faster traffic behind."
            if cond.get("active_penalty"):
                return f"Active penalty: {cond['active_penalty']}."
            return "Track is green, no active flags or penalties."
        if any(w in q for w in ("weather", "rain", "track temp", "air temp", "condition", "surface")):
            w = cond.get("weather", {})
            note = w.get("thermal_proxy_summary", "Tires nominal")
            vis_light = w.get("vision_lighting", "unknown")
            vis_str = f" Vision lighting: {vis_light}." if vis_light != "unknown" else ""
            return f"RaceRoom telemetry has no native weather sensors; {note}.{vis_str}"
        if "fuel" in q:
            return (
                f"You have {strat.get('fuel_left_l', 0):.1f} liters left, about "
                f"{strat.get('laps_remaining_on_fuel', 0):.1f} laps at {strat.get('fuel_per_lap_l', 0):.2f} liters per lap."
            )
        if "tire" in q or "tyre" in q or "temp" in q or "wear" in q:
            temps = live.get("tire_temps_c", {})
            wear = strat.get("tire_wear_pct", {})
            return (
                f"Rear temps are {temps.get('rl', 0):.0f} and {temps.get('rr', 0):.0f} Celsius, "
                f"minimum tire wear remaining is {min(wear.values()) if wear else 100:.0f} percent. Mode is {strat.get('mode', 'MANAGE')}."
            )
        if "push" in q or "conserve" in q or "pace" in q:
            gf = strat.get("gap_front_s")
            gb = strat.get("gap_behind_s")
            return (
                f"Mode is {strat.get('mode', 'MANAGE')}: {strat.get('headline', '')}. "
                f"Gap ahead {gf if gf is not None else 'N/A'} seconds, behind {gb if gb is not None else 'N/A'} seconds."
            )
        if ("time" in q or "corner" in q or "slow" in q or "improve" in q or "brake" in q) and corners:
            top = corners[0]
            return (
                f"Biggest loss is {top['corner']} at {top['delta_s']:+.2f} seconds, "
                f"minimum speed {top['min_speed_kph']:.0f} kph."
            )
        return f"{strat.get('mode', 'MANAGE')}: {strat.get('headline', 'All systems nominal.')}"

    async def answer_driver_radio(self, question: str, ctx: dict[str, Any]) -> str:
        payload = {
            "model": self.cfg.model,
            "stream": False,
            "think": False,
            "options": {"temperature": self.cfg.temperature, "num_predict": self.cfg.live_max_tokens},
            "messages": [
                {"role": "system", "content": LIVE_RADIO_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Telemetry context:\n{json.dumps(ctx)}\n\nDriver radio question: {question}",
                },
            ],
        }
        try:
            async with self.ollama_lock:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    r = await client.post(f"{self.cfg.ollama_url}/api/chat", json=payload)
                    r.raise_for_status()
                    self._ollama_online = True
                    text = r.json().get("message", {}).get("content", "").strip()
                    if text:
                        return text
        except Exception:
            self._ollama_online = False
        return self._deterministic_fallback_answer(question, ctx)

    async def debrief_chat(self, history: list[dict[str, str]], session_ctx: dict[str, Any]) -> tuple[str, bool]:
        messages = [
            {
                "role": "system",
                "content": f"{DEBRIEF_SYSTEM_PROMPT}\n\nSession telemetry summary:\n{json.dumps(session_ctx)}",
            },
            *history,
        ]
        payload = {
            "model": self.cfg.model,
            "stream": False,
            "think": False,
            "options": {"temperature": self.cfg.temperature, "num_predict": self.cfg.debrief_max_tokens},
            "messages": messages,
        }
        try:
            async with self.ollama_lock:
                async with httpx.AsyncClient(timeout=25.0) as client:
                    r = await client.post(f"{self.cfg.ollama_url}/api/chat", json=payload)
                    r.raise_for_status()
                    self._ollama_online = True
                    text = r.json().get("message", {}).get("content", "").strip()
                    if text:
                        return text, True
        except Exception:
            self._ollama_online = False

        last_q = history[-1]["content"] if history else ""
        fallback = self._deterministic_fallback_answer(last_q, session_ctx)
        return f"[Offline rule-based summary — start Ollama `{self.cfg.model}` for full AI debrief]\n\n{fallback}", False
