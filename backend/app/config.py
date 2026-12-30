"""Backend configuration loaded from environment and .env files.

Secrets are read only from the environment / local .env; they are never logged or
serialized into API responses. See .env.example for every supported variable.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent

# Local, git-ignored files; process environment always wins over these.
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(PROJECT_ROOT / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    host: str = "0.0.0.0"
    port: int = 8000
    device_token: str = field(default="", repr=False)
    device_id: str = "microduck-0fb4"
    provider: str = "mock"

    # ---- Qwen Realtime (only used when AI_PROVIDER=qwen) ----
    qwen_api_key: str = field(default="", repr=False)
    qwen_workspace_id: str = field(default="", repr=False)
    qwen_region: str = "cn-beijing"
    qwen_model: str = ""
    qwen_voice: str = ""
    qwen_ws_url: str = ""
    qwen_instructions: str = ""

    # Optional override for the robot head camera's PNG snapshot URL.  When
    # empty, the backend uses the device WebSocket peer's address on port 8080
    # (the mediad endpoint documented by the robot firmware).  Never put
    # credentials in this URL; it is not logged.
    microduck_camera_url: str = ""

    # ---- MockProvider ----
    mock_audio_path: Path = BACKEND_DIR / "assets" / "mock_response.wav"

    # ---- Audio / debugging ----
    debug_record_audio: bool = False
    debug_audio_dir: Path = PROJECT_ROOT / "data" / "debug_audio"
    debug_audio_retention_hours: float = 24.0

    max_capture_seconds: int = 60
    heartbeat_interval_ms: int = 5000
    device_timeout_seconds: float = 15.0

    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        midi_dir = PROJECT_ROOT / "data" / "debug_audio"
        return cls(
            host=os.environ.get("MICRODUCK_BIND_HOST", "0.0.0.0"),
            port=_env_int("MICRODUCK_BIND_PORT", 8000),
            device_token=os.environ.get("MICRODUCK_DEVICE_TOKEN", ""),
            device_id=os.environ.get("MICRODUCK_DEVICE_ID", "microduck-0fb4"),
            provider=os.environ.get("AI_PROVIDER", "mock").strip().lower() or "mock",
            qwen_api_key=os.environ.get("DASHSCOPE_API_KEY", ""),
            qwen_workspace_id=os.environ.get("QWEN_WORKSPACE_ID", ""),
            qwen_region=os.environ.get("QWEN_REGION", "cn-beijing").strip() or "cn-beijing",
            qwen_model=os.environ.get("QWEN_MODEL", "").strip(),
            qwen_voice=os.environ.get("QWEN_VOICE", "").strip(),
            qwen_ws_url=os.environ.get("QWEN_WS_URL", "").strip(),
            qwen_instructions=os.environ.get("QWEN_INSTRUCTIONS", "").strip(),
            microduck_camera_url=os.environ.get("MICRODUCK_CAMERA_URL", "").strip(),
            mock_audio_path=Path(
                os.environ.get("MOCK_AUDIO_PATH", str(BACKEND_DIR / "assets" / "mock_response.wav"))
            ),
            debug_record_audio=_env_bool("DEBUG_RECORD_AUDIO", False),
            debug_audio_dir=Path(os.environ.get("DEBUG_AUDIO_DIR", str(midi_dir))),
            debug_audio_retention_hours=_env_float("DEBUG_AUDIO_RETENTION_HOURS", 24.0),
            max_capture_seconds=_env_int("MAX_CAPTURE_SECONDS", 60),
            heartbeat_interval_ms=_env_int("HEARTBEAT_INTERVAL_MS", 5000),
            device_timeout_seconds=_env_float("DEVICE_TIMEOUT_SECONDS", 15.0),
            log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        )

    def public_summary(self) -> dict:
        """Safe-to-expose configuration summary (never includes secrets)."""
        return {
            "host": self.host,
            "port": self.port,
            "default_provider": self.provider,
            "device_token_configured": bool(self.device_token),
            "debug_record_audio": self.debug_record_audio,
            "qwen": {
                "api_key_configured": bool(self.qwen_api_key),
                "workspace_configured": bool(self.qwen_workspace_id),
                "region": self.qwen_region,
                "model": self.qwen_model,
            },
        }


# Convenience for scripts/tests; the app lifespan calls Settings.from_env() again.
def get_settings() -> Settings:
    return Settings.from_env()
