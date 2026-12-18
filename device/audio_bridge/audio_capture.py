"""ALSA capture session for the Audio Bridge (arecord + DSP in a worker thread)."""
from __future__ import annotations

import logging
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable

from .audio_processor import AudioQualityMeter, PcmStreamProcessor
from .config import AudioConfig

log = logging.getLogger(__name__)


@dataclass
class CaptureResult:
    stream_id: str
    reason: str            # stopped | cancelled | error | disconnected
    frames_sent: int
    bytes_sent: int
    sequence_number: int   # last sequence sent, -1 if none
    duration_s: float
    error_code: str | None = None
    error_message: str | None = None
    quality: dict | None = None


class CaptureSession:
    """One exclusive arecord session.

    Callbacks run on the capture worker thread:
      on_ready(stream_id)              after the 300 ms startup transient was discarded
      on_frame(stream_id, seq, pcm)    20 ms (960 bytes) 24 kHz mono S16_LE frames
      on_stopped(result)               exactly once per session
    """

    def __init__(
        self,
        cfg: AudioConfig,
        stream_id: str,
        discard_ms: int,
        *,
        on_ready: Callable[[str], None],
        on_frame: Callable[[str, int, bytes], None],
        on_stopped: Callable[[CaptureResult], None],
    ) -> None:
        self.cfg = cfg
        self.stream_id = stream_id
        self.discard_ms = discard_ms
        self._on_ready = on_ready
        self._on_frame = on_frame
        self._on_stopped = on_stopped
        self._stop_event = threading.Event()
        self._stop_reason = "stopped"
        self._thread: threading.Thread | None = None
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._finished = False
        self._started = False
        self._frames_sent = 0
        self._bytes_sent = 0
        self._seq = 0
        self._t0 = 0.0
        self._quality = AudioQualityMeter()

    @property
    def started(self) -> bool:
        return self._started

    @property
    def sequence(self) -> int:
        return self._seq

    @property
    def frames_sent(self) -> int:
        return self._frames_sent

    def start(self) -> None:
        if self._thread is not None:
            raise RuntimeError("capture session already started")
        self._t0 = time.monotonic()
        self._thread = threading.Thread(
            target=self._run, name=f"capture-{self.stream_id}", daemon=True
        )
        self._thread.start()

    def stop(self, reason: str = "user_stop") -> None:
        if self._finished:
            return
        if not self._stop_event.is_set():
            self._stop_reason = reason
            self._stop_event.set()
        self._terminate_proc()

    def join(self, timeout: float = 3.0) -> None:
        if self._thread is not None:
            self._thread.join(timeout=timeout)

    # ---------------- worker ----------------
    def _terminate_proc(self, proc: subprocess.Popen | None = None) -> None:
        target = proc or self._proc
        if target is not None and target.poll() is None:
            try:
                target.terminate()
            except Exception:
                pass

    def _sleep_interruptible(self, seconds: float) -> bool:
        """Return True if stop was requested while sleeping."""
        return self._stop_event.wait(seconds)

    @staticmethod
    def _drain_stderr(pipe, holder: dict) -> None:
        try:
            holder["data"] = pipe.read(4096) or b""
        except Exception:
            holder["data"] = b""

    def _finish(self, reason: str, *, code: str | None = None, message: str | None = None) -> None:
        with self._lock:
            if self._finished:
                return
            self._finished = True
            result = CaptureResult(
                stream_id=self.stream_id,
                reason=reason,
                frames_sent=self._frames_sent,
                bytes_sent=self._bytes_sent,
                sequence_number=self._seq - 1,
                duration_s=round(self._bytes_sent / 48000.0, 3),
                error_code=code,
                error_message=message,
                quality=self._quality.snapshot(),
            )
        try:
            self._on_stopped(result)
        except Exception:
            log.exception("capture on_stopped callback failed")

    def _run(self) -> None:
        attempt = 0
        max_attempts = max(1, int(self.cfg.startup_retries))
        delays = list(self.cfg.retry_delays_ms) or [200]
        while True:
            if self._stop_event.is_set():
                self._finish("cancelled")
                return
            attempt += 1
            proc: subprocess.Popen | None = None
            stderr_holder: dict = {}
            stderr_thread: threading.Thread | None = None
            try:
                proc = subprocess.Popen(
                    [
                        "arecord", "-q", "-D", self.cfg.capture_device,
                        "-t", "raw", "-f", "S16_LE",
                        "-c", str(self.cfg.capture_channels),
                        "-r", str(self.cfg.capture_rate),
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    bufsize=0,
                )
                self._proc = proc
                stderr_thread = threading.Thread(
                    target=self._drain_stderr, args=(proc.stderr, stderr_holder), daemon=True
                )
                stderr_thread.start()
                discard_frames = int(self.cfg.capture_rate * self.discard_ms / 1000)
                discard_bytes = discard_frames * self.cfg.capture_channels * 2
                remaining = discard_bytes
                eof = False
                while remaining > 0 and not self._stop_event.is_set():
                    chunk = proc.stdout.read(min(8192, remaining))
                    if not chunk:
                        eof = True
                        break
                    remaining -= len(chunk)
                if self._stop_event.is_set():
                    self._terminate_proc(proc)
                    self._reap(proc, stderr_thread, stderr_holder)
                    self._finish("cancelled")
                    return
                if eof:
                    rc = self._reap(proc, stderr_thread, stderr_holder)
                    err_text = (stderr_holder.get("data") or b"").decode("utf-8", "replace").strip()
                    busy = "busy" in err_text.lower()
                    log.warning("arecord failed before ready (rc=%s): %s", rc, err_text[:200])
                    if busy and attempt < max_attempts:
                        delay = delays[min(attempt - 1, len(delays) - 1)] / 1000.0
                        log.info("ALSA busy; retry %d/%d in %.2fs", attempt, max_attempts, delay)
                        if self._sleep_interruptible(delay):
                            self._finish("cancelled")
                            return
                        continue
                    code = "ALSA_BUSY" if busy else "CAPTURE_FAILED"
                    message = err_text[:300] or "arecord exited before capture became ready"
                    self._finish("error", code=code, message=message)
                    return

                # 300 ms transient discarded: capture is now usable.
                self._started = True
                try:
                    self._on_ready(self.stream_id)
                except Exception as exc:
                    log.warning("capture on_ready callback failed: %s", type(exc).__name__)
                    self._terminate_proc(proc)
                    self._reap(proc, stderr_thread, stderr_holder)
                    self._finish("error", code="READY_CALLBACK_FAILED", message=type(exc).__name__)
                    return

                processor = PcmStreamProcessor(
                    channels=self.cfg.capture_channels,
                    channel_index=self.cfg.capture_channel_index,
                    fs_in=self.cfg.capture_rate,
                    fs_out=self.cfg.target_rate,
                    num_taps=self.cfg.lowpass_taps,
                )
                frame_frames = int(self.cfg.capture_rate * self.cfg.chunk_ms / 1000)
                frame_bytes = frame_frames * self.cfg.capture_channels * 2
                read_error = False
                while not self._stop_event.is_set():
                    buf = bytearray()
                    while len(buf) < frame_bytes and not self._stop_event.is_set():
                        chunk = proc.stdout.read(frame_bytes - len(buf))
                        if not chunk:
                            break
                        buf.extend(chunk)
                    if self._stop_event.is_set():
                        break
                    if len(buf) < frame_bytes:
                        read_error = True
                        break
                    try:
                        pcm = processor.process(bytes(buf))
                    except Exception as exc:
                        log.exception("audio processing failed")
                        read_error = True
                        lock_msg = f"{type(exc).__name__}: {exc}"
                        self._terminate_proc(proc)
                        self._reap(proc, stderr_thread, stderr_holder)
                        self._finish("error", code="AUDIO_PROCESS_FAILED", message=lock_msg)
                        return
                    seq = self._seq
                    self._quality.feed(pcm)
                    self._seq += 1
                    self._frames_sent += 1
                    self._bytes_sent += len(pcm)
                    try:
                        self._on_frame(self.stream_id, seq, pcm)
                    except Exception as exc:
                        log.warning("capture on_frame callback failed: %s", type(exc).__name__)
                        self._terminate_proc(proc)
                        self._reap(proc, stderr_thread, stderr_holder)
                        self._finish("error", code="FRAME_SEND_FAILED", message=type(exc).__name__)
                        return

                self._terminate_proc(proc)
                rc = self._reap(proc, stderr_thread, stderr_holder)
                err_text = (stderr_holder.get("data") or b"").decode("utf-8", "replace").strip()
                if self._stop_event.is_set():
                    self._finish("stopped")
                else:
                    log.warning("arecord ended unexpectedly (rc=%s): %s", rc, err_text[:200])
                    self._finish("error", code="CAPTURE_EOF",
                                 message=err_text[:300] or "arecord ended unexpectedly")
                return
            except Exception as exc:
                log.exception("capture worker failed")
                if proc is not None:
                    self._terminate_proc(proc)
                    self._reap(proc, stderr_thread, stderr_holder)
                self._finish("error", code="CAPTURE_WORKER_ERROR", message=f"{type(exc).__name__}: {exc}")
                return

    def _reap(self, proc: subprocess.Popen, stderr_thread: threading.Thread | None, holder: dict) -> int | None:
        self._proc = None
        try:
            rc = proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
            try:
                rc = proc.wait(timeout=1)
            except Exception:
                rc = None
        if stderr_thread is not None:
            stderr_thread.join(timeout=1)
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream is not None:
                    stream.close()
            except Exception:
                pass
        return rc
