"""Audio Router: binary frame validation, sequence checking and optional debug capture.

Transport format (device <-> laptop): 24 kHz / mono / 16-bit LE PCM, 20 ms chunks
(960 bytes payload). Every binary frame is 4-byte big-endian sequence number +
payload. Sequence starts at 0 for each stream and increments by one.
"""
from __future__ import annotations

import logging
import struct
import time
from pathlib import Path

from app.config import Settings

log = logging.getLogger(__name__)

TRANSPORT_SAMPLE_RATE = 24000
TRANSPORT_CHANNELS = 1
TRANSPORT_SAMPLE_FORMAT = "s16le"
CHUNK_MS = 20
CHUNK_SAMPLES = TRANSPORT_SAMPLE_RATE * CHUNK_MS // 1000  # 480
CHUNK_BYTES = CHUNK_SAMPLES * 2  # 960
BYTES_PER_SECOND = TRANSPORT_SAMPLE_RATE * TRANSPORT_CHANNELS * 2  # 48000
HEADER = struct.Struct(">I")
MAX_FRAME_BYTES = 4096


class AudioFrameError(ValueError):
    pass


class AudioRouter:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._capture_stream: str | None = None
        self._capture_expected = 0
        self._capture_bytes = 0
        self._capture_debug_fh = None
        self._playback_stream: str | None = None
        self._playback_expected = 0
        self._pruned = False

    # ---------- capture (device -> backend) ----------
    def begin_capture(self, stream_id: str) -> None:
        self.end_capture()
        self._capture_stream = stream_id
        self._capture_expected = 0
        self._capture_bytes = 0
        if self._settings.debug_record_audio:
            try:
                directory = Path(self._settings.debug_audio_dir)
                directory.mkdir(parents=True, exist_ok=True)
                self._prune_debug_audio(directory)
                safe = "".join(ch for ch in stream_id if ch.isalnum() or ch in "-_")[:80]
                path = directory / f"capture_{int(time.time())}_{safe}.pcm"
                self._capture_debug_fh = open(path, "wb")
                log.info("debug audio recording enabled: %s", path.name)
            except Exception:
                log.exception("could not open debug capture file; continuing without debug recording")

    def end_capture(self) -> None:
        if self._capture_debug_fh is not None:
            try:
                self._capture_debug_fh.close()
            except Exception:
                pass
        self._capture_debug_fh = None
        self._capture_stream = None
        self._capture_expected = 0
        self._capture_bytes = 0

    def accept_capture_frame(self, data: bytes) -> tuple[int, bytes]:
        if self._capture_stream is None:
            raise AudioFrameError("no active capture stream")
        if len(data) < HEADER.size:
            raise AudioFrameError("audio frame too short")
        (seq,) = HEADER.unpack_from(data, 0)
        payload = data[HEADER.size :]
        if not payload:
            raise AudioFrameError("empty audio payload")
        if len(payload) % 2 != 0:
            raise AudioFrameError("PCM payload is not 16-bit aligned")
        if len(payload) > MAX_FRAME_BYTES:
            raise AudioFrameError("audio frame too large")
        if seq != self._capture_expected:
            raise AudioFrameError(
                f"sequence mismatch: expected {self._capture_expected}, got {seq}"
            )
        self._capture_expected += 1
        self._capture_bytes += len(payload)
        max_bytes = self._settings.max_capture_seconds * BYTES_PER_SECOND
        if self._capture_bytes > max_bytes:
            raise AudioFrameError(
                f"capture exceeded {self._settings.max_capture_seconds}s limit"
            )
        if self._capture_debug_fh is not None:
            try:
                self._capture_debug_fh.write(payload)
            except Exception:
                log.exception("debug capture write failed")
        return seq, payload

    @property
    def capture_bytes(self) -> int:
        return self._capture_bytes

    @property
    def capture_frames(self) -> int:
        return self._capture_expected

    # ---------- playback (backend -> device) ----------
    def begin_playback(self, stream_id: str) -> None:
        self._playback_stream = stream_id
        self._playback_expected = 0

    def end_playback(self) -> None:
        self._playback_stream = None
        self._playback_expected = 0

    def make_playback_frame(self, seq: int, pcm: bytes) -> bytes:
        if not pcm:
            raise AudioFrameError("empty playback chunk")
        if len(pcm) % 2 != 0:
            raise AudioFrameError("playback PCM is not 16-bit aligned")
        if len(pcm) > MAX_FRAME_BYTES:
            raise AudioFrameError("playback chunk too large")
        return HEADER.pack(seq) + pcm

    # ---------- debug cleanup ----------
    def _prune_debug_audio(self, directory: Path) -> None:
        if self._pruned:
            return
        self._pruned = True
        cutoff = time.time() - self._settings.debug_audio_retention_hours * 3600
        removed = 0
        for path in directory.glob("capture_*.pcm"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                pass
        if removed:
            log.info("pruned %d old debug audio file(s)", removed)
