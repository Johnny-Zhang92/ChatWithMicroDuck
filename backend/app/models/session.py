"""Session/UI-facing models."""
from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class SessionState(str, Enum):
    IDLE = "IDLE"
    PREPARING = "PREPARING"
    RECORDING = "RECORDING"
    PROCESSING = "PROCESSING"
    PLAYING = "PLAYING"


class DeviceState(str, Enum):
    IDLE = "IDLE"
    PREPARING = "PREPARING"
    CAPTURING = "CAPTURING"
    PLAYING = "PLAYING"
    BUSY = "BUSY"
    ERROR = "ERROR"


class ConversationEntry(BaseModel):
    id: str
    role: str  # user | assistant | system
    text: str
    timestamp: str
    provider: str | None = None
    simulated: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProviderStatus(BaseModel):
    name: str
    available: bool
    simulated: bool = False
    reason: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class SessionSnapshot(BaseModel):
    active: bool = False
    session_id: str | None = None
    state: SessionState = SessionState.IDLE
    provider: str | None = None
    simulated: bool | None = None
    stream_id: str | None = None
    error: str | None = None
    created_at: str | None = None
    conversation: list[ConversationEntry] = Field(default_factory=list)
    last_turn: dict[str, Any] | None = None
    turns_completed: int = 0
