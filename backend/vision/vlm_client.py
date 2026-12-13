from __future__ import annotations

import base64
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import httpx

from backend.telemetry.models import VisionConfig

VISION_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "driving_score": {"type": "integer"},
        "driving_line_rating": {
            "type": "string",
            "enum": ["optimal", "slightly_off", "wide", "early_apex", "late_apex", "straight", "unknown"],
        },
        "apex_verdict": {
            "type": "string",
            "enum": ["early", "hit", "late", "missed", "straight", "unknown"],
        },
        "entry_line": {"type": "string"},
        "apex_note": {"type": "string"},
        "exit_usage": {"type": "string"},
        "curb_usage": {"type": "string"},
        "track_limits_status": {
            "type": "string",
            "enum": ["clean", "borderline", "off_track", "unknown"],
        },
        "track_limits_note": {"type": "string"},
        "traffic_assessment": {"type": "string"},
        "consistency_note": {"type": "string"},
        "coaching_tip": {"type": "string"},
        "visual_lighting": {
            "type": "string",
            "enum": ["bright_day", "overcast", "low_sun", "dim", "unknown"],
        },
        "visual_visibility": {
            "type": "string",
            "enum": ["clear", "glare", "hazy", "unknown"],
        },
        "observed_conditions": {"type": "string"},
        "confidence": {"type": "number"},
    },
    "required": [
        "driving_score",
        "driving_line_rating",
        "apex_verdict",
        "track_limits_status",
        "coaching_tip",
        "visual_lighting",
        "visual_visibility",
        "confidence",
    ],
}


@dataclass
class VisionModelCheck:
    ollama_online: bool = False
    model_found: bool = False
    supports_vision: bool | None = None
    available_vision_models: list[str] = field(default_factory=list)
    error: str | None = None


@dataclass
class VisionModelOutput:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


class VisionClient(ABC):
    @abstractmethod
    async def check_model(self, model: str) -> VisionModelCheck:
        pass

    @abstractmethod
    async def list_vision_models(self) -> list[str]:
        pass

    @abstractmethod
    async def analyze_frame(
        self,
        jpeg_bytes: bytes,
        telemetry_prompt_context: dict[str, Any],
        model: str,
        config: VisionConfig,
        question: str | None = None,
    ) -> VisionModelOutput:
        pass


def _looks_like_vision_model(name: str) -> bool:
    low = name.lower()
    return any(tok in low for tok in ("vl", "vision", "llava", "minicpm-v", "moondream", "gemma3", "llama3.2-vision"))


class OllamaVisionClient(VisionClient):
    def __init__(self, ollama_url: str = "http://localhost:11434") -> None:
        self.ollama_url = ollama_url.rstrip("/")

    async def list_vision_models(self) -> list[str]:
        try:
            async with httpx.AsyncClient(timeout=2.5) as client:
                r = await client.get(f"{self.ollama_url}/api/tags")
                r.raise_for_status()
                models = [m.get("name", "") for m in r.json().get("models", []) if m.get("name")]
                return [m for m in models if _looks_like_vision_model(m)]
        except Exception:
            return []

    async def check_model(self, model: str) -> VisionModelCheck:
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                tags_r = await client.get(f"{self.ollama_url}/api/tags")
                tags_r.raise_for_status()
                all_models = [m.get("name", "") for m in tags_r.json().get("models", []) if m.get("name")]
                vis_models = [m for m in all_models if _looks_like_vision_model(m)]

                show_r = await client.post(f"{self.ollama_url}/api/show", json={"model": model})
                if show_r.status_code != 200:
                    return VisionModelCheck(
                        ollama_online=True,
                        model_found=False,
                        supports_vision=None,
                        available_vision_models=vis_models,
                        error=f"Model '{model}' not installed in Ollama",
                    )
                show_data = show_r.json()
                caps = show_data.get("capabilities") or []
                if caps:
                    supports_vis = "vision" in [str(c).lower() for c in caps]
                else:
                    supports_vis = _looks_like_vision_model(model)
                if supports_vis and model not in vis_models:
                    vis_models.append(model)
                return VisionModelCheck(
                    ollama_online=True,
                    model_found=True,
                    supports_vision=supports_vis,
                    available_vision_models=vis_models,
                    error=None if supports_vis else f"Model '{model}' lacks vision capability",
                )
        except Exception as exc:
            return VisionModelCheck(ollama_online=False, error=str(exc))

    async def analyze_frame(
        self,
        jpeg_bytes: bytes,
        telemetry_prompt_context: dict[str, Any],
        model: str,
        config: VisionConfig,
        question: str | None = None,
    ) -> VisionModelOutput:
        b64 = base64.b64encode(jpeg_bytes).decode("ascii")
        user_prompt = (
            f"Analyze this RaceRoom cockpit/chase view frame fused with live telemetry.\n"
            f"Telemetry context: {json.dumps(telemetry_prompt_context)}\n"
        )
        if question:
            user_prompt += f"Driver question: {question}\n"
        user_prompt += (
            "Evaluate racing line (entry, apex, exit, curb usage), track limits, nearby traffic, "
            "visual lighting/visibility, and give one concise actionable coaching_tip."
        )

        payload = {
            "model": model,
            "stream": False,
            "think": False,
            "keep_alive": config.keep_alive,
            "format": VISION_RESPONSE_SCHEMA,
            "options": {"temperature": 0.2, "num_predict": 320},
            "messages": [
                {
                    "role": "system",
                    "content": "You are an expert motorsport driving coach & race engineer. Respond strictly with valid JSON matching the schema.",
                },
                {
                    "role": "user",
                    "content": user_prompt,
                    "images": [b64],
                },
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=config.timeout_s) as client:
                r = await client.post(f"{self.ollama_url}/api/chat", json=payload)
                r.raise_for_status()
                content = r.json().get("message", {}).get("content", "").strip()
                parsed = json.loads(content)
                return VisionModelOutput(ok=True, data=parsed)
        except Exception as exc:
            return VisionModelOutput(ok=False, error=str(exc))
