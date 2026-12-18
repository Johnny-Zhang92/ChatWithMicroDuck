"""ALSA streaming playback session for the Audio Bridge (aplay + writer thread)."""
from __future__ import annotations

import logging
import queue
import struct
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .config import AudioConfig

log = logging.getLogger(__name__)

HEADER = struct.Struct(">I")
MAX_FRAME_BYTES = 4096
MAX_TOTAL_BYTES = 60 * 48000  # 60 s safety bound for one playback stream


class PlaybackStartError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class PlaybackFrameError(ValueError):
    pass


@dataclass
class PlaybackResult:
    stream_id: str
    reason: str            # finished | stopped | error | disconnected
    frames_received: int
    bytes_received: int
    sequence_number: int
    duration_s: float
    error_code: str | None = None
    error_message: str | None = None


class PlaybackSession:
    def __init__(
        self,
        cfg: AudioConfig,
        stream_id: str,
        *,
        on_finished: Callable[[PlaybackResult], None],
    ) -> None:
        self.cfg = cfg
        self.stream_id = stream_id
        self._on_finished = on_finished
        self._proc: subprocess.Popen | None = None
        self._stderr_thread: threading.Thread | None = None
        self._stderr_holder: dict = {}
        self._writer: threading.Thread | None = None
        self._queue: queue.Queue[bytes | None] = queue.Queue()
        self._expected_seq = 0
        self._frames = 0
        self._bytes = 0
        self._finished = False
        self._finish_lock = threading.Lock()
        self._abort_reason: str | None = None
        self._aborted = threading.Event()
        self._error_code: str | None = None
        self._error_message: str | None = None

    @property
    def started(self) -> bool:
        return self._proc is not None and self._writer is not None

    @property
    def frames_received(self) -> int:
        return self._frames

    @property
    def bytes_received(self) -> int:
        return self._bytes

    @staticmethod
    def _drain_stderr(pipe, holder: dict) -> None:
        try:
            holder["data"] = pipe.read(4096) or b""
        except Exception:
            holder["data"] = b""

    def start(self) -> None:
        """Open aplay, retrying briefly on ALSA busy. Raises PlaybackStartError."""
        max_attempts = max(1, int(self.cfg.startup_retries))
        delays = list(self.cfg.retry_delays_ms) or [200]
        last_err = ""
        for attempt in range(1, max_attempts + 1):
            stderr_holder: dict = {}
            proc = subprocess.Popen(
                [
                    "aplay", "-q", "-D", self.cfg.playback_device,
                    "-t", "raw", "-f", "S16_LE", "-c", "1",
                    "-r", str(self.cfg.target_rate),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                bufsize=0,
            )
            stderr_thread = threading.Thread(
                target=self._drain_stderr, args=(proc.stderr, stderr_holder), daemon=True
            )
            stderr_thread.start()
            time.sleep(0.20)
            if proc.poll() is None:
                self._proc = proc
                self._stderr_thread = stderr_thread
                self._stderr_holder = stderr_holder
                self._writer = threading.Thread(
                    target=self._run_writer, name=f"playback-{self.stream_id}", daemon=True
                )
                self._writer.start()
                return
            # aplay died immediately (usually EBUSY)
            try:
                proc.wait(timeout=1)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            stderr_thread.join(timeout=1)
            last_err = (stderr_holder.get("data") or b"").decode("utf-8", "replace").strip()
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    if stream is not None:
                        stream.close()
                except Exception:
                    pass
            busy = "busy" in last_err.lower()
            if busy and attempt < max_attempts:
                delay = delays[min(attempt - 1, len(delays) - 1)] / 1000.0
                log.info("aplay ALSA busy; retry %d/%d in %.2fs", attempt, max_attempts, delay)
                time.sleep(delay)
                continue
            code = "ALSA_BUSY" if busy else "PLAYBACK_START_FAILED"
            raise PlaybackStartError(code, last_err[:300] or "aplay failed to start")
        raise PlaybackStartError("PLAYBACK_START_FAILED", last_err[:300] or "aplay failed to start")

    def accept_frame(self, data: bytes) -> None:
        if self._aborted.is_set():
            raise PlaybackFrameError("playback already aborted")
        if len(data) < HEADER.size:
            raise PlaybackFrameError("audio frame too short")
        (seq,) = HEADER.unpack_from(data, 0)
        payload = data[HEADER.size:]
        if not payload:
            raise PlaybackFrameError("empty audio payload")
        if len(payload) % 2 != 0:
            raise PlaybackFrameError("PCM payload is not 16-bit aligned")
        if len(payload) > MAX_FRAME_BYTES:
            raise PlaybackFrameError("audio frame too large")
        if seq != self._expected_seq:
            self.abort("error", "PLAYBACK_SEQ_MISMATCH",
                       f"expected {self._expected_seq}, got {seq}")
            raise PlaybackFrameError(
                f"sequence mismatch: expected {self._expected_seq}, got {seq}"
            )
        if self._bytes + len(payload) > MAX_TOTAL_BYTES:
            self.abort("error", "PLAYBACK_TOO_LONG", "playback stream exceeds 60 s")
            raise PlaybackFrameError("playback stream exceeds 60 s")
        self._expected_seq += 1
        self._frames += 1
        self._bytes += len(payload)
        self._queue.put(payload)

    def finish(self, reason: str = "finished") -> None:
        """Called on playback.stop from the laptop.

        reason == "finished": drain queued audio, close stdin, wait for aplay
        to exit naturally. Any other reason aborts playback immediately.
        """
        if reason == "finished":
            self._queue.put(None)
        else:
            self.abort(reason if reason in ("error", "disconnected", "stopped", "cancelled", "session_stop") else "stopped")

    def abort(self, reason: str = "stopped", code: str | None = None, message: str | None = None) -> None:
        if self._aborted.is_set():
            return
        self._abort_reason = reason
        if code:
            self._error_code = code
        if message:
            self._error_message = message
        self._aborted.set()
        self._queue.put(None)
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def join(self, timeout: float = 3.0) -> None:
        if self._writer is not None:
            self._writer.join(timeout=timeout)

    # ---------------- writer thread ----------------
    def _run_writer(self) -> None:
        proc = self._proc
        assert proc is not None and proc.stdin is not None
        error_code: str | None = None
        error_message: str | None = None
        try:
            while True:
                item = self._queue.get()
                if item is None:
                    break
                if self._aborted.is_set():
                    break
                try:
                    proc.stdin.write(item)
                except (BrokenPipeError, OSError) as exc:
                    error_code = "PLAYBACK_BROKEN_PIPE"
                    error_message = type(exc).__name__
                    break
            try:
                proc.stdin.close()
            except Exception:
                pass
            try:
                rc = proc.wait(timeout=15.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
                rc = proc.wait(timeout=2.0)
            stderr_text = ""
            if self._stderr_thread is not None:
                self._stderr_thread.join(timeout=1.0)
            stderr_text = (self._stderr_holder.get("data") or b"").decode("utf-8", "replace").strip()
            if self._aborted.is_set():
                reason = self._abort_reason or "stopped"
                if self._error_code:
                    error_code = self._error_code
                    error_message = self._error_message
            elif rc != 0 or error_code:
                reason = "error"
                error_code = error_code or "PLAYBACK_FAILED"
                error_message = error_message or stderr_text[:300] or f"aplay exited with {rc}"
            else:
                reason = "finished"
        except Exception as exc:
            log.exception("playback writer failed")
            try:
                proc.kill()
            except Exception:
                pass
            try:
                proc.wait(timeout=2.0)
            except Exception:
                pass
            reason = "error"
            error_code = error_code or "PLAYBACK_WRITER_ERROR"
            error_message = f"{type(exc).__name__}: {exc}"
        finally:
            self._finish(reason, error_code, error_message)

    def _finish(self, reason: str, code: str | None, message: str | None) -> None:
        with self._finish_lock:
            if self._finished:
                return
            self._finished = True
            result = PlaybackResult(
                stream_id=self.stream_id,
                reason=reason,
                frames_received=self._frames,
                bytes_received=self._bytes,
                sequence_number=self._expected_seq - 1,
                duration_s=round(self._bytes / 48000.0, 3),
                error_code=code,
                error_message=message,
            )
        try:
            self._on_finished(result)
        except Exception:
            log.exception("playback on_finished callback failed")
