"""MockProvider: validates the software/audio pipeline without any cloud API.

It does NOT perform speech recognition. It never emits transcript.* events and
every piece of text/audio it produces is marked simulated=True. The response
audio is a short fixed 24 kHz mono PCM prompt (assets/mock_response.wav) that
the Microduck speaker must play completely.
"""
from __future__ import annotations

import asyncio
import logging
import math
import struct
import wave
from pathlib import Path

from app.models.events import ProviderEvent, ProviderEventType
from app.providers.base import BaseProvider

log = logging.getLogger(__name__)

TRANSPORT_SAMPLE_RATE = 24000
CHUNK_MS = 20
CHUNK_SAMPLES = TRANSPORT_SAMPLE_RATE * CHUNK_MS // 1000  # 480
CHUNK_BYTES = CHUNK_SAMPLES * 2  # 960


def _fallback_tone() -> bytes:
    """Two soft tones ~1.5 s, 24 kHz mono S16_LE (used only if the WAV is missing)."""
    rate = TRANSPORT_SAMPLE_RATE
    samples: list[int] = []
    for freq, seconds in ((660.0, 0.45), (880.0, 0.45), (660.0, 0.3)):
        n = int(rate * seconds)
        for i in range(n):
            fade = min(1.0, i / (rate * 0.02), (n - 1 - i) / (rate * 0.02))
            samples.append(int(0.16 * fade * math.sin(2 * math.pi * freq * i / rate) * 32767))
    return struct.pack("<" + "h" * len(samples), *samples)


def _load_mock_audio(path: Path) -> tuple[bytes, str]:
    try:
        with wave.open(str(path), "rb") as w:
            if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != TRANSPORT_SAMPLE_RATE:
                raise ValueError(
                    f"unsupported WAV: {w.getframerate()} Hz, {w.getnchannels()} ch, {w.getsampwidth() * 8} bit"
                )
            pcm = w.readframes(w.getnframes())
        if not pcm:
            raise ValueError("empty WAV")
        return pcm, str(path)
    except Exception as exc:
        log.warning("mock audio asset unusable (%s); using generated tone fallback", exc)
        return _fallback_tone(), "generated-tone"


def _split_text(text: str, parts: int = 3) -> list[str]:
    """Split text at sentence punctuation into a few well-sized deltas."""
    pieces: list[str] = []
    current = ""
    for ch in text:
        current += ch
        if ch in "。！？!?.;；\n":
            pieces.append(current)
            current = ""
    if current:
        pieces.append(current)
    if len(pieces) <= parts:
        return pieces or [text]
    # merge adjacent pieces into roughly equal chunks
    merged: list[str] = []
    step = math.ceil(len(pieces) / parts)
    for i in range(0, len(pieces), step):
        merged.append("".join(pieces[i : i + step]))
    return merged


class MockProvider(BaseProvider):
    name = "mock"
    simulated = True

    def __init__(self, audio_path: Path | None = None, simulated_latency_s: float = 0.15) -> None:
        super().__init__()
        path = audio_path or Path(__file__).resolve().parents[2] / "assets" / "mock_response.wav"
        self._audio_pcm, self._audio_source = _load_mock_audio(path)
        self._simulated_latency_s = simulated_latency_s
        self._connected = False
        self._audio_bytes = 0
        self._audio_frames = 0
        self._input_chunks = 0
        self._turn_active = False
        self._generation_task: asyncio.Task | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def status(self) -> dict:
        return {
            "name": "mock",
            "available": True,
            "simulated": True,
            "reason": None,
            "details": {
                "speech_recognition": False,
                "mock_audio_source": self._audio_source,
                "mock_audio_seconds": round(len(self._audio_pcm) / 2 / TRANSPORT_SAMPLE_RATE, 3),
            },
        }

    async def connect(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._connected = True

    async def start_session(self, session_id: str) -> None:
        if not self._connected:
            await self.connect()
        self._session_id = session_id
        self._reset_turn_counters()

    def _reset_turn_counters(self) -> None:
        self._audio_bytes = 0
        self._audio_frames = 0
        self._input_chunks = 0

    async def send_audio(self, pcm: bytes, sequence_number: int) -> None:
        if not self._connected:
            raise RuntimeError("MockProvider not connected")
        self._audio_bytes += len(pcm)
        self._audio_frames += 1
        self._input_chunks += 1

    async def finish_input(self) -> None:
        if self._generation_task and not self._generation_task.done():
            raise RuntimeError("a mock response is already being generated")
        self._turn_active = True
        # snapshot metrics for this turn; counters reset when the turn is consumed
        metrics = {
            "input_bytes": self._audio_bytes,
            "input_frames": self._audio_frames,
            "input_seconds": round(self._audio_bytes / (TRANSPORT_SAMPLE_RATE * 2), 3),
        }
        self._generation_task = asyncio.create_task(self._generate(metrics))

    async def _generate(self, metrics: dict) -> None:
        try:
            await asyncio.sleep(self._simulated_latency_s)
            text = (
                f"【模拟回答】已收到 {metrics['input_seconds']:.2f} 秒音频"
                f"（{metrics['input_bytes']} 字节，{metrics['input_frames']} 帧）。"
                "这是 MockProvider 的固定链路测试回答，未进行真实语音识别。"
            )
            meta = {
                "provider": "mock",
                "simulated": True,
                "speech_recognition": False,
                **metrics,
                "mock_audio_source": self._audio_source,
            }
            for part in _split_text(text):
                await self._emit(
                    ProviderEvent(
                        type=ProviderEventType.RESPONSE_TEXT_DELTA,
                        session_id=self._session_id,
                        text=part,
                        simulated=True,
                        metadata=meta,
                    )
                )
                await asyncio.sleep(0.02)
            pcm = self._audio_pcm
            for offset in range(0, len(pcm), CHUNK_BYTES):
                chunk = pcm[offset : offset + CHUNK_BYTES]
                if not chunk:
                    break
                await self._emit(
                    ProviderEvent(
                        type=ProviderEventType.RESPONSE_AUDIO_CHUNK,
                        session_id=self._session_id,
                        audio=chunk,
                        simulated=True,
                        metadata=meta,
                    )
                )
            await self._emit(
                ProviderEvent(
                    type=ProviderEventType.RESPONSE_COMPLETED,
                    session_id=self._session_id,
                    text=text,
                    simulated=True,
                    metadata={
                        **meta,
                        "audio_seconds": round(len(pcm) / 2 / TRANSPORT_SAMPLE_RATE, 3),
                        "audio_chunks": (len(pcm) + CHUNK_BYTES - 1) // CHUNK_BYTES,
                    },
                )
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("MockProvider generation failed")
            await self._emit(
                ProviderEvent(
                    type=ProviderEventType.PROVIDER_ERROR,
                    session_id=self._session_id,
                    text=f"MockProvider internal error: {type(exc).__name__}",
                    simulated=True,
                    metadata={"provider": "mock"},
                )
            )
        finally:
            self._turn_active = False
            self._reset_turn_counters()

    async def close(self) -> None:
        if self._generation_task and not self._generation_task.done():
            self._generation_task.cancel()
            try:
                await self._generation_task
            except (asyncio.CancelledError, Exception):
                pass
        self._connected = False
        self._finish_events()
