"""Protocol envelopes and unified provider events."""
from __future__ import annotations

import time
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

PROTOCOL_VERSION = 1


class ProtocolError(ValueError):
    pass


class Envelope(BaseModel):
    model_config = ConfigDict(extra="allow")

    version: int = PROTOCOL_VERSION
    type: str
    message_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    timestamp: int = Field(default_factory=lambda: int(time.time() * 1000))
    payload: dict[str, Any] = Field(default_factory=dict)


def make_message(type_: str, payload: dict[str, Any] | None = None, **overrides: Any) -> dict:
    msg = Envelope(type=type_, payload=payload or {}, **overrides)
    return msg.model_dump()


def parse_message(raw: str) -> Envelope:
    try:
        env = Envelope.model_validate_json(raw)
    except Exception as exc:  # pydantic ValidationError or JSON decode error
        raise ProtocolError(f"invalid message: {type(exc).__name__}") from exc
    if env.version != PROTOCOL_VERSION:
        raise ProtocolError(f"unsupported protocol version: {env.version}")
    if not env.type:
        raise ProtocolError("empty message type")
    return env


# ---- Message type constants (see shared/protocol.md) ----
class DeviceToServer:
    HELLO = "device.hello"
    HEARTBEAT = "device.heartbeat"
    STATUS = "device.status"
    PONG = "device.pong"
    CAPTURE_READY = "audio.capture.ready"
    CAPTURE_STARTED = "audio.capture.started"
    CAPTURE_STOPPED = "audio.capture.stopped"
    PLAYBACK_STARTED = "audio.playback.started"
    PLAYBACK_FINISHED = "audio.playback.finished"
    SKILL_RESULT = "skill.result"
    ERROR = "device.error"


class ServerToDevice:
    WELCOME = "device.welcome"
    PING = "device.ping"
    ERROR = "server.error"
    CAPTURE_START = "capture.start"
    CAPTURE_STOP = "capture.stop"
    PLAYBACK_START = "playback.start"
    PLAYBACK_STOP = "playback.stop"
    SKILL_EXECUTE = "skill.execute"


class UiToServer:
    HELLO = "ui.hello"
    PTT_START = "ptt.start"
    PTT_STOP = "ptt.stop"
    SESSION_START = "session.start"
    SESSION_STOP = "session.stop"


class ServerToUi:
    WELCOME = "ui.welcome"
    DEVICE_STATUS = "device.status"
    SESSION_STATE = "session.state"
    SESSION_STARTED = "session.started"
    SESSION_STOPPED = "session.stopped"
    TRANSCRIPT_PARTIAL = "transcript.partial"
    TRANSCRIPT_FINAL = "transcript.final"
    RESPONSE_TEXT_DELTA = "response.text.delta"
    RESPONSE_COMPLETED = "response.completed"
    CONVERSATION_ENTRY = "conversation.entry"
    PROVIDER_STATUS = "provider.status"
    ERROR = "error"
    NOTICE = "system.notice"


class ProviderEventType:
    TRANSCRIPT_PARTIAL = "transcript.partial"
    TRANSCRIPT_FINAL = "transcript.final"
    RESPONSE_TEXT_DELTA = "response.text.delta"
    RESPONSE_AUDIO_CHUNK = "response.audio.chunk"
    TOOL_CALLS = "provider.tool.calls"
    RESPONSE_COMPLETED = "response.completed"
    PROVIDER_ERROR = "provider.error"


class ProviderEvent(BaseModel):
    """Unified provider output event. Audio bytes are never sent to the UI."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    type: str
    session_id: str | None = None
    stream_id: str | None = None
    text: str | None = None
    audio: bytes | None = Field(default=None, repr=False)
    simulated: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
