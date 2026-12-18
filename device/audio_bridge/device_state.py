"""Thread-safe device state and metrics shared by the Audio Bridge threads."""
from __future__ import annotations

import threading
from enum import Enum


class DeviceState(str, Enum):
    IDLE = "IDLE"
    PREPARING = "PREPARING"
    CAPTURING = "CAPTURING"
    PLAYING = "PLAYING"
    BUSY = "BUSY"
    ERROR = "ERROR"


class DeviceStateStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state = DeviceState.IDLE
        self._active_stream: str | None = None
        self._active_kind: str | None = None
        self._metrics: dict = {
            "captures_completed": 0,
            "captures_failed": 0,
            "playbacks_completed": 0,
            "playbacks_failed": 0,
            "frames_captured": 0,
            "frames_played": 0,
            "last_capture_seconds": 0.0,
            "last_playback_seconds": 0.0,
            "last_capture_quality": None,
            "last_error": None,
        }
        self._last_duck_echo: dict | None = None

    def set_state(self, state: DeviceState, active_stream: str | None = None,
                  active_kind: str | None = None) -> None:
        with self._lock:
            self._state = state
            self._active_stream = active_stream
            self._active_kind = active_kind

    @property
    def state(self) -> DeviceState:
        with self._lock:
            return self._state

    @property
    def active_stream(self) -> str | None:
        with self._lock:
            return self._active_stream

    def set_duck_echo(self, info: dict) -> None:
        with self._lock:
            self._last_duck_echo = info

    def record_capture(self, result) -> None:
        with self._lock:
            if result.reason == "error":
                self._metrics["captures_failed"] += 1
                self._metrics["last_error"] = result.error_code or result.error_message
            else:
                self._metrics["captures_completed"] += 1
                self._metrics["last_capture_seconds"] = result.duration_s
                self._metrics["last_capture_quality"] = result.quality
            self._metrics["frames_captured"] += result.frames_sent

    def record_playback(self, result) -> None:
        with self._lock:
            if result.reason == "error":
                self._metrics["playbacks_failed"] += 1
                self._metrics["last_error"] = result.error_code or result.error_message
            else:
                self._metrics["playbacks_completed"] += 1
                self._metrics["last_playback_seconds"] = result.duration_s
            self._metrics["frames_played"] += result.frames_received

    def set_error(self, message: str | None) -> None:
        with self._lock:
            self._metrics["last_error"] = message

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "state": self._state.value,
                "active_stream": self._active_stream,
                "active_kind": self._active_kind,
                "metrics": dict(self._metrics),
                "duck_echo": dict(self._last_duck_echo) if self._last_duck_echo else None,
            }
