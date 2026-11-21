from __future__ import annotations

import asyncio
import threading
from typing import Callable, Awaitable

import numpy as np

from backend.config import PTTConfig


class PTTListener:
    """
    Listens for Push-to-Talk via global keyboard hotkey (`pynput`) and optional
    steering wheel / gamepad button (`inputs`), recording 16 kHz mono PCM while held.
    """

    def __init__(
        self,
        cfg: PTTConfig,
        sample_rate: int,
        loop: asyncio.AbstractEventLoop,
        on_audio_ready: Callable[[bytes], Awaitable[None]],
        on_state_change: Callable[[bool], Awaitable[None]] | None = None,
    ) -> None:
        self.cfg = cfg
        self.sample_rate = sample_rate
        self.loop = loop
        self.on_audio_ready = on_audio_ready
        self.on_state_change = on_state_change
        self._active = False
        self._chunks: list[np.ndarray] = []
        self._stream = None
        self._kb_listener = None
        self._stop_event = threading.Event()
        self._gamepad_thread: threading.Thread | None = None
        self.available = False
        self.error: str | None = None

    def start(self) -> None:
        try:
            import sounddevice as sd
            from pynput import keyboard

            self._sd = sd
            target_key = self.cfg.keyboard_key.lower()

            def _matches(key) -> bool:
                try:
                    if hasattr(key, "char") and key.char and key.char.lower() == target_key:
                        return True
                    if hasattr(key, "name") and key.name and key.name.lower() == target_key:
                        return True
                except Exception:
                    pass
                return False

            def _on_press(key):
                if _matches(key) and not self._active:
                    self._begin_capture()

            def _on_release(key):
                if _matches(key) and self._active:
                    self._end_capture()

            self._kb_listener = keyboard.Listener(on_press=_on_press, on_release=_on_release)
            self._kb_listener.daemon = True
            self._kb_listener.start()
            self.available = True
        except Exception as exc:
            self.error = str(exc)
            self.available = False

        if self.cfg.gamepad_button:
            self._gamepad_thread = threading.Thread(target=self._poll_gamepad, daemon=True)
            self._gamepad_thread.start()

    def _poll_gamepad(self) -> None:
        try:
            from inputs import get_gamepad

            btn = self.cfg.gamepad_button
            while not self._stop_event.is_set():
                events = get_gamepad()
                for ev in events:
                    if ev.code == btn:
                        if ev.state == 1 and not self._active:
                            self._begin_capture()
                        elif ev.state == 0 and self._active:
                            self._end_capture()
        except Exception as exc:
            self.error = f"Gamepad PTT unavailable: {exc}"

    def _begin_capture(self) -> None:
        self._active = True
        self._chunks = []
        if self.on_state_change:
            asyncio.run_coroutine_threadsafe(self.on_state_change(True), self.loop)
        try:
            def _callback(indata, frames, time_info, status):
                if self._active:
                    self._chunks.append(indata.copy())

            self._stream = self._sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="int16",
                callback=_callback,
            )
            self._stream.start()
        except Exception as exc:
            self.error = str(exc)
            self._active = False

    def _end_capture(self) -> None:
        self._active = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self.on_state_change:
            asyncio.run_coroutine_threadsafe(self.on_state_change(False), self.loop)
        if self._chunks:
            pcm = np.concatenate(self._chunks, axis=0).tobytes()
            asyncio.run_coroutine_threadsafe(self.on_audio_ready(pcm), self.loop)

    def stop(self) -> None:
        self._stop_event.set()
        if self._kb_listener is not None:
            self._kb_listener.stop()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
