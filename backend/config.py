from __future__ import annotations

import os
import tomllib
from pathlib import Path
from pydantic import BaseModel, Field

from backend.telemetry.models import VisionConfig


class TelemetryConfig(BaseModel):
    source: str = "r3e_shm"  # "r3e_shm" or "replay"
    poll_hz: int = 30
    stream_hz: int = 10
    data_dir: str = "data"
    replay_file: str = ""


class AIConfig(BaseModel):
    ollama_url: str = "http://localhost:11434"
    model: str = "qwen2.5:7b"
    live_max_tokens: int = 90
    debrief_max_tokens: int = 450
    temperature: float = 0.2
    rephrase_proactive_alerts: bool = False


class VoiceConfig(BaseModel):
    enabled: bool = True
    pitwall_readout: bool = True
    stt_model: str = "base.en"
    stt_device: str = "cpu"
    stt_compute_type: str = "int8"
    piper_model_path: str = "models/en_US-lessac-medium.onnx"
    audio_sample_rate: int = 16000
    speak_on_straights_only: bool = True


class PTTConfig(BaseModel):
    keyboard_key: str = "v"
    gamepad_button: str = ""


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000


class AppConfig(BaseModel):
    telemetry: TelemetryConfig = Field(default_factory=TelemetryConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    ptt: PTTConfig = Field(default_factory=PTTConfig)
    vision: VisionConfig = Field(default_factory=VisionConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)


def load_config(config_path: str | Path | None = None) -> AppConfig:
    path = Path(config_path or os.environ.get("RACE_ENGINEER_CONFIG", "config.toml"))
    data: dict = {}
    if path.exists():
        with path.open("rb") as f:
            data = tomllib.load(f)

    cfg = AppConfig(**data)
    if env_source := os.environ.get("R3E_SOURCE"):
        cfg.telemetry.source = env_source
    if env_model := os.environ.get("OLLAMA_MODEL"):
        cfg.ai.model = env_model
    if env_vision_model := os.environ.get("OLLAMA_VISION_MODEL"):
        cfg.vision.model = env_vision_model
    if env_data_dir := os.environ.get("RACE_ENGINEER_DATA_DIR"):
        cfg.telemetry.data_dir = env_data_dir
    return cfg
