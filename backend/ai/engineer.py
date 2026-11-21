from __future__ import annotations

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
    RadioEvent,
    RadioPriority,
    StrategyState,
    TelemetryFrame,
)

LIVE_RADIO_SYSTEM_PROMPT = """You are an F1/GT3 race engineer speaking over pit-wall radio to your driver on track in RaceRoom.
Rules:
1. Be ultra-concise (1 to 2 short spoken sentences max). No markdown, no bullet points, no filler.
2. Answer strictly from the provided JSON telemetry & strategy context. Never invent numbers.
3. Prioritize actionable calls: braking points, apex speed, throttle exit, fuel laps left, tire temp/wear, gaps, and push/conserve/box calls."""

DEBRIEF_SYSTEM_PROMPT = """You are an expert motorsport performance & race strategy engineer conducting a post-stint debrief.
Analyze the provided session JSON (lap times, corner-by-corner deltas vs PB, braking points, lockups/wheelspin, fuel burn, and tire temps/wear).
Give clear, structured, actionable feedback:
- Top time-loss corners and exact technique fixes
- Stint pace, tire thermal/wear management, and fuel strategy observations
- Practical setup or driving adjustments for the next stint."""


class EngineerOrchestrator:
    """
    Coordinates proactive straightaway-aware radio alerts, live two-way PTT radio Q&A,
    and post-stint conversational debriefing via local Ollama.
    """

    def __init__(self, ai_config: AIConfig, speak_on_straights_only: bool = True) -> None:
        self.cfg = ai_config
        self.speak_on_straights_only = speak_on_straights_only
        self._cooldowns: dict[str, float] = {}
        self._pending_straight_queue: deque[tuple[str, RadioPriority]] = deque(maxlen=6)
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
        return ctx

    def enqueue_alerts(self, alerts: list[StrategyAlert], coaching_tips: list[str], now: float | None = None) -> None:
        ts = now or time.time()
        for a in alerts:
            cooldown = 18.0 if a.priority == RadioPriority.CRITICAL else 40.0
            if ts - self._cooldowns.get(a.key, 0.0) >= cooldown:
                self._cooldowns[a.key] = ts
                self._pending_straight_queue.append((a.message, a.priority))

        for idx, tip in enumerate(coaching_tips):
            key = f"coach_{idx}_{tip.split(' ')[0]}"
            if ts - self._cooldowns.get(key, 0.0) >= 55.0:
                self._cooldowns[key] = ts
                self._pending_straight_queue.append((tip, RadioPriority.COACHING))

    def pop_ready_callout(self, frame: TelemetryFrame) -> RadioEvent | None:
        """Pop an alert when safe to speak (critical immediately, others on straightaways)."""
        if not self._pending_straight_queue:
            return None

        on_straight = abs(frame.lat_g) < 0.35 and frame.brake < 0.10 and frame.car_speed_kph > 65.0
        msg, prio = self._pending_straight_queue[0]
        if prio == RadioPriority.CRITICAL or not self.speak_on_straights_only or on_straight:
            self._pending_straight_queue.popleft()
            return RadioEvent(
                id=str(uuid.uuid4()),
                timestamp=time.time(),
                speaker="engineer",
                priority=prio,
                text=msg,
                lap_number=frame.lap_number,
            )
        return None

    def _deterministic_fallback_answer(self, question: str, ctx: dict[str, Any]) -> str:
        q = question.lower()
        strat = ctx.get("strategy", {})
        live = ctx.get("live", {})
        corners = ctx.get("worst_corners_latest_lap", [])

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
        if "gap" in q or "push" in q or "conserve" in q or "pace" in q:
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
        """Returns (reply_text, used_ollama)."""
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
            "options": {"temperature": self.cfg.temperature, "num_predict": self.cfg.debrief_max_tokens},
            "messages": messages,
        }
        try:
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
