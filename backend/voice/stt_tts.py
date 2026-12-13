from __future__ import annotations

import asyncio
import inspect
import io
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

import numpy as np

from backend.config import VoiceConfig


class LocalVoiceEngine:
    """
    Local offline speech pipeline:
    - STT: faster-whisper (CPU int8 default to preserve GPU VRAM for RaceRoom, or CUDA)
    - TTS: piper-tts neural human voice (supports both synthesize_wav and legacy synthesize),
      with automatic Windows SAPI fallback if Piper is not installed.
    """

    def __init__(self, cfg: VoiceConfig) -> None:
        self.cfg = cfg
        self._whisper: Any = None
        self._piper: Any = None
        self._speak_lock = asyncio.Lock()
        self.stt_error: str | None = None
        self.tts_error: str | None = None

    def _ensure_whisper(self) -> bool:
        if self._whisper is not None:
            return True
        if not self.cfg.enabled:
            return False
        try:
            from faster_whisper import WhisperModel

            try:
                self._whisper = WhisperModel(
                    self.cfg.stt_model,
                    device=self.cfg.stt_device,
                    compute_type=self.cfg.stt_compute_type,
                )
            except Exception:
                self._whisper = WhisperModel(self.cfg.stt_model, device="cpu", compute_type="int8")
            self.stt_error = None
            return True
        except Exception as exc:
            self.stt_error = str(exc)
            return False

    def _ensure_piper(self) -> bool:
        if self._piper is not None:
            return True
        if not self.cfg.enabled:
            return False
        model_path = Path(self.cfg.piper_model_path)
        if not model_path.exists():
            self.tts_error = f"Piper voice model not found at {model_path}"
            return False
        try:
            from piper.voice import PiperVoice

            self._piper = PiperVoice.load(str(model_path))
            self.tts_error = None
            return True
        except Exception as exc:
            self.tts_error = str(exc)
            return False

    def status(self) -> dict[str, Any]:
        return {
            "enabled": self.cfg.enabled,
            "pitwall_readout": self.cfg.pitwall_readout,
            "stt_loaded": self._whisper is not None,
            "stt_error": self.stt_error,
            "tts_loaded": self._piper is not None,
            "tts_error": self.tts_error,
            "piper_model_exists": Path(self.cfg.piper_model_path).exists(),
        }

    def transcribe_pcm16(self, pcm_bytes: bytes, sample_rate: int = 16000) -> str:
        if not pcm_bytes or not self._ensure_whisper():
            return ""
        audio_f32 = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if len(audio_f32) < sample_rate * 0.2:
            return ""
        segments, _ = self._whisper.transcribe(audio_f32, beam_size=1, vad_filter=True)
        return " ".join(seg.text.strip() for seg in segments).strip()

    async def speak(self, text: str) -> bool:
        if not text or not self.cfg.enabled:
            return False
        async with self._speak_lock:
            return await asyncio.to_thread(self._speak_sync, text)

    def _synthesize_piper_wav(self, text: str) -> tuple[int, np.ndarray]:
        wav_buf = io.BytesIO()
        if hasattr(self._piper, "synthesize_wav"):
            with wave.open(wav_buf, "wb") as wav_file:
                self._piper.synthesize_wav(text, wav_file)
        else:
            sig = inspect.signature(self._piper.synthesize)
            if len(sig.parameters) >= 2:
                with wave.open(wav_buf, "wb") as wav_file:
                    self._piper.synthesize(text, wav_file)
            else:
                chunks = list(self._piper.synthesize(text))
                if not chunks:
                    return 22050, np.zeros(0, dtype=np.float32)
                sr = int(getattr(chunks[0], "sample_rate", 22050))
                pcm = b"".join(getattr(c, "audio_int16_bytes", b"") for c in chunks)
                samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
                return sr, samples

        wav_buf.seek(0)
        with wave.open(wav_buf, "rb") as wav_in:
            sr = wav_in.getframerate()
            frames = wav_in.readframes(wav_in.getnframes())
        samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        return sr, samples

    def _speak_windows_sapi(self, text: str) -> bool:
        if sys.platform != "win32":
            return False
        try:
            safe_text = text.replace("'", "''")
            ps = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.Speak('{safe_text}')"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                check=True,
                timeout=15,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except Exception:
            return False

    def _speak_sync(self, text: str) -> bool:
        if self._ensure_piper():
            try:
                import sounddevice as sd

                sr, samples = self._synthesize_piper_wav(text)
                if len(samples) > 0:
                    sd.play(samples, samplerate=sr, blocking=True)
                    return True
            except Exception as exc:
                self.tts_error = str(exc)

        return self._speak_windows_sapi(text)
