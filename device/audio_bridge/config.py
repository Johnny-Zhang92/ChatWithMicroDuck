"""Configuration loading for the Microduck Audio Bridge (YAML via PyYAML)."""
from __future__ import annotations

import base64
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "config.yaml"


@dataclass
class AudioConfig:
    capture_device: str = "plughw:CARD=aic3104,DEV=0"
    playback_device: str = "plughw:CARD=aic3104,DEV=0"
    capture_rate: int = 48000
    capture_channels: int = 2
    capture_channel_index: int = 1
    target_rate: int = 24000
    chunk_ms: int = 20
    discard_ms: int = 300
    startup_retries: int = 3
    retry_delays_ms: tuple[int, ...] = (200, 500, 1000)
    lowpass_taps: int = 95


@dataclass
class DeviceConfig:
    server_url: str
    token: str = field(repr=False)
    device_id: str = "microduck-0fb4"
    name: str = "Microduck"
    control_socket: str = "/run/duck-echo/control.sock"
    control_timeout_s: float = 1.5
    heartbeat_s: float = 5.0
    reconnect_min_s: float = 1.0
    reconnect_max_s: float = 30.0
    log_level: str = "INFO"
    log_file: str | None = None
    version: str = "0.1.0"
    audio: AudioConfig = field(default_factory=AudioConfig)

    def summary(self) -> dict:
        """Safe config summary (no token)."""
        return {
            "server_url": self.server_url,
            "device_id": self.device_id,
            "name": self.name,
            "control_socket": self.control_socket,
            "heartbeat_s": self.heartbeat_s,
            "reconnect_min_s": self.reconnect_min_s,
            "reconnect_max_s": self.reconnect_max_s,
            "audio": {
                "capture_device": self.audio.capture_device,
                "playback_device": self.audio.playback_device,
                "capture_rate": self.audio.capture_rate,
                "capture_channels": self.audio.capture_channels,
                "capture_channel_index": self.audio.capture_channel_index,
                "target_rate": self.audio.target_rate,
                "chunk_ms": self.audio.chunk_ms,
                "discard_ms": self.audio.discard_ms,
                "lowpass_taps": self.audio.lowpass_taps,
            },
            "token_configured": bool(self.token),
        }


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def load_config(path: str | os.PathLike | None = None) -> DeviceConfig:
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    raw: dict = {}
    if cfg_path.exists():
        loaded = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        if loaded is not None:
            if not isinstance(loaded, dict):
                raise ValueError("device config root must be a mapping")
            raw = loaded
    server = raw.get("server") or {}
    auth = raw.get("auth") or {}
    device = raw.get("device") or {}
    audio = raw.get("audio") or {}
    duck = raw.get("duck_echo") or {}
    net = raw.get("network") or {}
    logging_cfg = raw.get("logging") or {}

    # Environment overrides keep the token out of the repository if desired.
    token = os.environ.get("MICRODUCK_DEVICE_TOKEN") or str(auth.get("token") or "")
    url = os.environ.get("MICRODUCK_SERVER_URL") or str(server.get("url") or "")
    device_id = os.environ.get("MICRODUCK_DEVICE_ID") or str(device.get("id") or "microduck-0fb4")
    if not url:
        raise ValueError("server.url is required")
    if not (url.startswith("ws://") or url.startswith("wss://")):
        raise ValueError("server.url must start with ws:// or wss://")
    if not token:
        raise ValueError("auth.token (or MICRODUCK_DEVICE_TOKEN) is required")

    retry_delays = audio.get("retry_delays_ms") or (200, 500, 1000)
    if not isinstance(retry_delays, (list, tuple)):
        retry_delays = (200, 500, 1000)
    audio_cfg = AudioConfig(
        capture_device=str(audio.get("capture_device") or "plughw:CARD=aic3104,DEV=0"),
        playback_device=str(audio.get("playback_device") or "plughw:CARD=aic3104,DEV=0"),
        capture_rate=_as_int(audio.get("capture_rate"), 48000),
        capture_channels=_as_int(audio.get("capture_channels"), 2),
        capture_channel_index=_as_int(audio.get("capture_channel_index"), 1),
        target_rate=_as_int(audio.get("target_rate"), 24000),
        chunk_ms=_as_int(audio.get("chunk_ms"), 20),
        discard_ms=_as_int(audio.get("discard_ms"), 300),
        startup_retries=_as_int(audio.get("startup_retries"), 3),
        retry_delays_ms=tuple(int(x) for x in retry_delays),
        lowpass_taps=_as_int(audio.get("lowpass_taps"), 95),
    )
    if audio_cfg.capture_rate != 48000 or audio_cfg.target_rate != 24000:
        raise ValueError("M1 requires capture_rate=48000 and target_rate=24000")
    if audio_cfg.capture_channels != 2 or audio_cfg.capture_channel_index != 1:
        raise ValueError("M1 requires stereo capture with the right channel (index 1)")
    if audio_cfg.chunk_ms != 20:
        raise ValueError("M1 protocol requires 20 ms chunks")
    if not 0 <= audio_cfg.discard_ms <= 1000:
        raise ValueError("discard_ms must be within 0..1000")

    return DeviceConfig(
        server_url=url,
        token=token,
        device_id=device_id,
        name=str(device.get("name") or "Microduck"),
        control_socket=str(duck.get("control_socket") or "/run/duck-echo/control.sock"),
        control_timeout_s=float(duck.get("timeout_s") or 1.5),
        heartbeat_s=float(net.get("heartbeat_s") or 5.0),
        reconnect_min_s=float(net.get("reconnect_min_s") or 1.0),
        reconnect_max_s=float(net.get("reconnect_max_s") or 30.0),
        log_level=str(logging_cfg.get("level") or "INFO").upper(),
        log_file=(str(logging_cfg["file"]) if logging_cfg.get("file") else None),
        audio=audio_cfg,
    )
