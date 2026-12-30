"""Microduck Audio Bridge entrypoint.

Responsibilities (M1): exclusive ALSA capture/playback, discard the microphone
startup transient, right-channel extraction, 48k -> 24k anti-aliased resample,
24 kHz mono S16_LE WebSocket transport, read-only duck-echo status gating,
state/heartbeat reporting and automatic reconnect.

It also executes a small allow-listed set of non-locomotion robotd skills
(quack, nod, shake head, look forward, clamped head target); see robot_skills.py.
It never starts a walking policy or asks for a gait, and it never calls any
duck-echo `set` method. Run as the `radxa` user in the foreground:
    python3 -m audio_bridge.main --config /home/radxa/microduck-ai-companion/device/config/config.yaml
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import socket
import struct
import sys
import threading
import time
import uuid
from typing import Any

from .audio_capture import CaptureResult, CaptureSession
from .audio_playback import PlaybackFrameError, PlaybackResult, PlaybackSession, PlaybackStartError
from .config import DeviceConfig, load_config
from .device_state import DeviceState, DeviceStateStore
from .robot_skills import SafeRobotSkillService
from .ws_client import WebSocketClient, WebSocketClosed, WebSocketError

PROTOCOL_VERSION = 1
TARGET_RATE = 24000
TARGET_CHANNELS = 1
TARGET_FORMAT = "s16le"
TARGET_CHUNK_MS = 20
log = logging.getLogger("audio_bridge")


def _message(type_: str, payload: dict[str, Any]) -> str:
    return json.dumps({
        "version": PROTOCOL_VERSION,
        "type": type_,
        "message_id": uuid.uuid4().hex,
        "timestamp": int(time.time() * 1000),
        "payload": payload,
    }, ensure_ascii=False)


def query_duck_echo(path: str, timeout: float) -> dict[str, Any]:
    """Read-only query of /run/duck-echo/control.sock status (never `set`)."""
    info: dict[str, Any] = {"ok": False, "listening": None, "music": None,
                            "source": None, "denoise": None, "error": None}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(path)
            sock.sendall(b'{"method":"status"}\n')
            buf = bytearray()
            while not buf.endswith(b"\n") and len(buf) < 16384:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
        obj = json.loads(buf.decode("utf-8"))
        if not obj.get("ok") or not isinstance(obj.get("status"), dict):
            info["error"] = "status response missing ok/status"
            return info
        st = obj["status"]
        listening = st.get("listening")
        music = st.get("music")
        if not isinstance(listening, bool) or not isinstance(music, bool):
            info["error"] = "status fields not boolean"
            return info
        info.update({
            "ok": True,
            "listening": listening,
            "music": music,
            "source": st.get("microphone_source"),
            "denoise": st.get("denoise"),
        })
    except Exception as exc:
        info["error"] = type(exc).__name__
    return info


class DeviceBridge:
    def __init__(self, cfg: DeviceConfig) -> None:
        self.cfg = cfg
        self.state = DeviceStateStore()
        self._ws: WebSocketClient | None = None
        self._capture: CaptureSession | None = None
        self._playback: PlaybackSession | None = None
        self._resource_lock = threading.RLock()
        self._shutdown_event = threading.Event()
        self._conn_stop = threading.Event()
        self._heartbeat_thread: threading.Thread | None = None
        self._heartbeat_s = cfg.heartbeat_s
        self._backoff = cfg.reconnect_min_s
        self._capture_discard_ms = cfg.audio.discard_ms
        self._last_duck_echo: dict[str, Any] | None = None
        self._started_at = time.time()
        self._skills: SafeRobotSkillService | None = None

    # ---------------- lifecycle ----------------
    def request_shutdown(self) -> None:
        self._shutdown_event.set()
        ws = self._ws
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass

    def run_forever(self) -> None:
        while not self._shutdown_event.is_set():
            self._conn_stop = threading.Event()
            ws: WebSocketClient | None = None
            try:
                ws = WebSocketClient(
                    self.cfg.server_url,
                    headers={"Authorization": f"Bearer {self.cfg.token}"},
                    connect_timeout=5.0,
                )
                ws.connect()
                self._ws = ws
                log.info("connected to %s", self.cfg.server_url)
                self._send_hello()
                self._start_heartbeat()
                self._skills = SafeRobotSkillService(
                    send_result=self._send_skill_result,
                    duck_echo_guard=self._skill_duck_echo_guard,
                    audio_idle=self._skill_audio_idle,
                )
                self._skills.start()
                while not self._shutdown_event.is_set():
                    msg = ws.recv(timeout=1.0)
                    if msg is None:
                        if not ws.connected:
                            break
                        continue
                    kind, data = msg
                    if kind == "text":
                        self._handle_text(data)
                    elif kind == "binary":
                        self._handle_binary(data)
            except WebSocketClosed as exc:
                if not self._shutdown_event.is_set():
                    log.warning("websocket closed: %s", exc)
            except WebSocketError as exc:
                if not self._shutdown_event.is_set():
                    log.warning("websocket error: %s", exc)
            except Exception as exc:
                if not self._shutdown_event.is_set():
                    log.warning("connection error: %s: %s", type(exc).__name__, str(exc)[:160])
            finally:
                self._cleanup_connection()
            if self._shutdown_event.is_set():
                break
            delay = self._backoff
            log.info("reconnecting in %.1f s", delay)
            self._shutdown_event.wait(delay)
            self._backoff = min(self._backoff * 2.0, self.cfg.reconnect_max_s)

    def _cleanup_connection(self) -> None:
        self._conn_stop.set()
        skills, self._skills = self._skills, None
        if skills is not None:
            try:
                skills.close()
            except Exception:
                log.exception("error closing safe robot skills during cleanup")
        ws, self._ws = self._ws, None
        with self._resource_lock:
            cap, self._capture = self._capture, None
            pb, self._playback = self._playback, None
        if cap is not None:
            try:
                cap.stop("disconnected")
                cap.join(3.0)
            except Exception:
                log.exception("error stopping capture during cleanup")
        if pb is not None:
            try:
                pb.abort("disconnected", "CONNECTION_LOST", "websocket disconnected")
                pb.join(3.0)
            except Exception:
                log.exception("error stopping playback during cleanup")
        hb, self._heartbeat_thread = self._heartbeat_thread, None
        if hb is not None and hb.is_alive():
            hb.join(timeout=2.0)
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        if not self._shutdown_event.is_set():
            self.state.set_state(DeviceState.IDLE)
            log.info("disconnected; local audio resources released")

    # ---------------- send helpers ----------------
    def _send_json(self, type_: str, payload: dict[str, Any]) -> None:
        ws = self._ws
        if ws is None or not ws.connected:
            raise WebSocketClosed("not connected")
        ws.send_text(_message(type_, payload))

    def _try_send_json(self, type_: str, payload: dict[str, Any]) -> bool:
        try:
            self._send_json(type_, payload)
            return True
        except Exception as exc:
            log.debug("could not send %s: %s", type_, type(exc).__name__)
            ws = self._ws
            if ws is not None:
                try:
                    ws.close()
                except Exception:
                    pass
            return False

    def _send_binary(self, data: bytes) -> None:
        ws = self._ws
        if ws is None or not ws.connected:
            raise WebSocketClosed("not connected")
        ws.send_binary(data)

    def _status_payload(self) -> dict[str, Any]:
        return self.state.snapshot()

    def _send_status(self) -> None:
        self._try_send_json("device.status", self._status_payload())

    def _send_skill_result(self, payload: dict[str, Any]) -> None:
        self._try_send_json("skill.result", payload)

    def _skill_duck_echo_guard(self) -> tuple[bool, str]:
        """Read-only duck-echo check used before a safe skill touches audio/head."""
        info = query_duck_echo(self.cfg.control_socket, self.cfg.control_timeout_s)
        self._last_duck_echo = info
        if not info.get("ok"):
            return False, f"duck-echo status unreadable ({info.get('error')})"
        if info.get("listening") or info.get("music"):
            return False, (
                f"duck-echo listening={info.get('listening')} music={info.get('music')}"
            )
        return True, ""

    def _skill_audio_idle(self) -> bool:
        with self._resource_lock:
            return (
                self._capture is None
                and self._playback is None
                and self.state.state is DeviceState.IDLE
            )

    def _send_hello(self) -> None:
        payload = {
            "device_id": self.cfg.device_id,
            "name": self.cfg.name,
            "version": self.cfg.version,
            "hostname": socket.gethostname(),
            "capabilities": {
                "capture": {
                    "device": self.cfg.audio.capture_device,
                    "native_rate": self.cfg.audio.capture_rate,
                    "native_channels": self.cfg.audio.capture_channels,
                    "active_channel": self.cfg.audio.capture_channel_index,
                    "discard_ms": self.cfg.audio.discard_ms,
                },
                "playback": {
                    "device": self.cfg.audio.playback_device,
                    "rate": self.cfg.audio.target_rate,
                    "channels": TARGET_CHANNELS,
                    "sample_format": TARGET_FORMAT,
                },
                "transport": {
                    "sample_rate": TARGET_RATE,
                    "channels": TARGET_CHANNELS,
                    "sample_format": TARGET_FORMAT,
                    "chunk_ms": TARGET_CHUNK_MS,
                    "binary_header": "big-endian uint32 sequence_number",
                },
                "duck_echo_control": "read_only_status",
                "safe_skills": {
                    "skills": ["quack", "nod", "shake_head", "look_forward", "move_head"],
                    "locomotion": False,
                    "robotd_socket": "/run/robotd.sock",
                },
            },
        }
        self._send_json("device.hello", payload)

    def _start_heartbeat(self) -> None:
        self._conn_stop = threading.Event()

        def loop() -> None:
            while not self._conn_stop.wait(self._heartbeat_s):
                if self._shutdown_event.is_set():
                    return
                try:
                    self._send_json("device.heartbeat", self._status_payload())
                except Exception as exc:
                    log.debug("heartbeat failed: %s", type(exc).__name__)
                    ws = self._ws
                    if ws is not None:
                        try:
                            ws.close()
                        except Exception:
                            pass
                    return

        self._heartbeat_thread = threading.Thread(target=loop, name="heartbeat", daemon=True)
        self._heartbeat_thread.start()

    # ---------------- inbound messages ----------------
    def _handle_text(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
            if not isinstance(msg, dict):
                raise ValueError("message is not an object")
            if msg.get("version") != PROTOCOL_VERSION:
                raise ValueError("unsupported protocol version")
            mtype = msg.get("type")
            payload = msg.get("payload")
            if not isinstance(payload, dict):
                payload = {}
        except Exception as exc:
            log.warning("invalid JSON message from laptop: %s", type(exc).__name__)
            return
        try:
            if mtype == "device.welcome":
                self._backoff = self.cfg.reconnect_min_s
                hb_ms = payload.get("heartbeat_interval_ms")
                if isinstance(hb_ms, (int, float)) and 1.0 <= hb_ms / 1000.0 <= 60.0:
                    self._heartbeat_s = hb_ms / 1000.0
                log.info("server welcome received (heartbeat=%.1fs)", self._heartbeat_s)
                self._send_status()
            elif mtype == "device.ping":
                self._send_json("device.pong", {"ping_id": payload.get("ping_id")})
            elif mtype == "capture.start":
                self._handle_capture_start(payload)
            elif mtype == "capture.stop":
                self._handle_capture_stop(payload)
            elif mtype == "playback.start":
                self._handle_playback_start(payload)
            elif mtype == "playback.stop":
                self._handle_playback_stop(payload)
            elif mtype == "skill.execute":
                self._handle_skill_execute(payload)
            elif mtype == "server.error":
                log.warning("server error: %s %s", payload.get("code"), str(payload.get("message"))[:200])
            else:
                log.debug("ignoring unknown server message type: %s", mtype)
        except WebSocketClosed:
            raise
        except Exception:
            log.exception("error handling server message %s", mtype)
            self._try_send_json("device.error", {"code": "COMMAND_FAILED", "message": "internal error"})

    def _handle_skill_execute(self, payload: dict[str, Any]) -> None:
        request_id = payload.get("request_id")
        skill = payload.get("skill")
        arguments = payload.get("arguments", {})
        if not isinstance(request_id, str) or not request_id or len(request_id) > 128:
            log.warning("skill.execute missing/invalid request_id")
            self._try_send_json("device.error", {
                "code": "BAD_REQUEST", "message": "skill.execute requires request_id",
            })
            return

        def reject(code: str, message: str) -> None:
            self._send_skill_result({
                "request_id": request_id,
                "skill": skill if isinstance(skill, str) else "",
                "ok": False,
                "code": code,
                "message": message,
            })

        if not isinstance(skill, str) or not skill or len(skill) > 64:
            reject("BAD_REQUEST", "skill.execute requires a skill name")
            return
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            reject("invalid_arguments", "arguments must be an object")
            return
        if len(json.dumps(arguments, ensure_ascii=False)) > 4096:
            reject("invalid_arguments", "arguments are too large")
            return
        skills = self._skills
        if skills is None or not skills.submit(request_id, skill, arguments):
            reject("busy", "safe skill worker is unavailable or busy")

    @staticmethod
    def _valid_format(payload: dict[str, Any]) -> bool:
        fmt = payload.get("format") or {}
        return (
            isinstance(fmt, dict)
            and fmt.get("sample_rate") == TARGET_RATE
            and fmt.get("channels") == TARGET_CHANNELS
            and fmt.get("sample_format") == TARGET_FORMAT
            and fmt.get("chunk_ms") == TARGET_CHUNK_MS
        )

    def _check_duck_echo(self) -> tuple[bool, dict[str, Any]]:
        info = query_duck_echo(self.cfg.control_socket, self.cfg.control_timeout_s)
        self._last_duck_echo = info
        self.state.set_duck_echo({
            "ok": info.get("ok"),
            "listening": info.get("listening"),
            "music": info.get("music"),
            "error": info.get("error"),
        })
        if not info.get("ok"):
            return False, info
        if info.get("listening") or info.get("music"):
            return False, info
        return True, info

    def _reject(self, code: str, message: str, stream_id: str | None = None) -> None:
        payload = {"code": code, "message": message}
        if stream_id:
            payload["stream_id"] = stream_id
        self.state.set_error(code)
        self._try_send_json("device.error", payload)
        self._try_send_json("device.status", self._status_payload())

    def _handle_capture_start(self, payload: dict[str, Any]) -> None:
        stream_id = str(payload.get("stream_id") or "")
        if not stream_id:
            self._reject("BAD_REQUEST", "capture.start requires stream_id")
            return
        with self._resource_lock:
            if self._capture is not None or self._playback is not None or self.state.state is not DeviceState.IDLE:
                self._reject("BUSY", f"device is {self.state.state.value}", stream_id)
                return
            if not self._valid_format(payload):
                self._reject("UNSUPPORTED_FORMAT",
                             "only 24000 Hz / mono / s16le / 20 ms transport is supported", stream_id)
                return
            discard_ms = payload.get("discard_ms", self.cfg.audio.discard_ms)
            if not isinstance(discard_ms, int) or not 0 <= discard_ms <= 1000:
                self._reject("BAD_REQUEST", "discard_ms must be 0..1000", stream_id)
                return
            ok, info = self._check_duck_echo()
            if not ok:
                if info.get("ok"):
                    reason = f"duck-echo listening={info.get('listening')} music={info.get('music')}"
                else:
                    reason = f"duck-echo status unreadable ({info.get('error')})"
                self._reject("DUCK_ECHO_BUSY", reason, stream_id)
                return
            self._capture_discard_ms = discard_ms
            self.state.set_state(DeviceState.PREPARING, stream_id, "capture")
            session = CaptureSession(
                self.cfg.audio, stream_id, discard_ms,
                on_ready=self._on_capture_ready,
                on_frame=self._on_capture_frame,
                on_stopped=self._on_capture_stopped,
            )
            self._capture = session
        log.info("capture.start %s (discard=%d ms)", stream_id, discard_ms)
        self._send_status()
        session.start()

    def _handle_capture_stop(self, payload: dict[str, Any]) -> None:
        stream_id = str(payload.get("stream_id") or "")
        reason = str(payload.get("reason") or "user_stop")
        with self._resource_lock:
            cap = self._capture
        if cap is None or (stream_id and cap.stream_id != stream_id):
            log.debug("capture.stop ignored (no matching capture)")
            return
        log.info("capture.stop %s reason=%s", stream_id, reason)
        cap.stop("user_stop")

    def _on_capture_ready(self, stream_id: str) -> None:
        with self._resource_lock:
            cap = self._capture
        if cap is None or cap.stream_id != stream_id:
            return
        self.state.set_state(DeviceState.CAPTURING, stream_id, "capture")
        log.info("capture.ready %s (first %d ms discarded)", stream_id, cap.discard_ms)
        self._try_send_json("audio.capture.ready", {
            "stream_id": stream_id,
            "sample_rate": TARGET_RATE,
            "channels": TARGET_CHANNELS,
            "sample_format": TARGET_FORMAT,
            "chunk_ms": TARGET_CHUNK_MS,
            "discard_ms": cap.discard_ms,
            "sequence_number": 0,
        })
        self._try_send_json("audio.capture.started", {"stream_id": stream_id})
        self._send_status()

    def _on_capture_frame(self, stream_id: str, seq: int, pcm: bytes) -> None:
        frame = struct.pack(">I", seq) + pcm
        self._send_binary(frame)

    def _on_capture_stopped(self, result: CaptureResult) -> None:
        with self._resource_lock:
            if self._capture is not None and self._capture.stream_id == result.stream_id:
                self._capture = None
        self.state.record_capture(result)
        self.state.set_state(DeviceState.IDLE)
        quality = result.quality or {}
        log.info("capture stopped: %s reason=%s frames=%d seq=%d quality=%s",
                 result.stream_id, result.reason, result.frames_sent, result.sequence_number,
                 json.dumps(quality, ensure_ascii=False))
        if result.error_code:
            self._try_send_json("device.error", {
                "code": result.error_code,
                "message": result.error_message or "capture error",
                "stream_id": result.stream_id,
            })
        self._try_send_json("audio.capture.stopped", {
            "stream_id": result.stream_id,
            "reason": result.reason,
            "frames_sent": result.frames_sent,
            "bytes_sent": result.bytes_sent,
            "sequence_number": result.sequence_number,
            "audio_seconds": result.duration_s,
            "quality": quality,
        })
        self._try_send_json("device.status", self._status_payload())

    def _handle_playback_start(self, payload: dict[str, Any]) -> None:
        stream_id = str(payload.get("stream_id") or "")
        if not stream_id:
            self._reject("BAD_REQUEST", "playback.start requires stream_id")
            return
        with self._resource_lock:
            if self._capture is not None or self._playback is not None or self.state.state is not DeviceState.IDLE:
                self._reject("BUSY", f"device is {self.state.state.value}", stream_id)
                return
            if not self._valid_format(payload):
                self._reject("UNSUPPORTED_FORMAT",
                             "only 24000 Hz / mono / s16le / 20 ms transport is supported", stream_id)
                return
            ok, info = self._check_duck_echo()
            if not ok:
                if info.get("ok"):
                    reason = f"duck-echo listening={info.get('listening')} music={info.get('music')}"
                else:
                    reason = f"duck-echo status unreadable ({info.get('error')})"
                self._reject("DUCK_ECHO_BUSY", reason, stream_id)
                return
            self.state.set_state(DeviceState.PREPARING, stream_id, "playback")
        self._send_status()
        session = PlaybackSession(self.cfg.audio, stream_id, on_finished=self._on_playback_finished)
        try:
            session.start()
        except PlaybackStartError as exc:
            self.state.set_error(exc.code)
            self.state.set_state(DeviceState.IDLE)
            self._try_send_json("device.error", {
                "code": exc.code, "message": exc.message, "stream_id": stream_id,
            })
            self._try_send_json("device.status", self._status_payload())
            return
        with self._resource_lock:
            self._playback = session
        self.state.set_state(DeviceState.PLAYING, stream_id, "playback")
        log.info("playback.start %s (aplay opened)", stream_id)
        self._try_send_json("audio.playback.started", {
            "stream_id": stream_id,
            "sample_rate": TARGET_RATE,
            "channels": TARGET_CHANNELS,
            "sample_format": TARGET_FORMAT,
            "chunk_ms": TARGET_CHUNK_MS,
            "sequence_number": 0,
        })
        self._send_status()

    def _handle_binary(self, data: bytes) -> None:
        with self._resource_lock:
            pb = self._playback
        if pb is None:
            self._try_send_json("device.error", {"code": "NO_ACTIVE_PLAYBACK", "message": "audio frame without playback.start"})
            return
        try:
            pb.accept_frame(data)
        except PlaybackFrameError as exc:
            log.warning("playback frame rejected: %s", exc)
            self._try_send_json("device.error", {
                "code": "PLAYBACK_FRAME_ERROR", "message": str(exc), "stream_id": pb.stream_id,
            })
            pb.abort("error", "PLAYBACK_FRAME_ERROR", str(exc))

    def _handle_playback_stop(self, payload: dict[str, Any]) -> None:
        stream_id = str(payload.get("stream_id") or "")
        reason = str(payload.get("reason") or "finished")
        with self._resource_lock:
            pb = self._playback
        if pb is None or (stream_id and pb.stream_id != stream_id):
            log.debug("playback.stop ignored (no matching playback)")
            return
        log.info("playback.stop %s reason=%s", stream_id, reason)
        pb.finish(reason)

    def _on_playback_finished(self, result: PlaybackResult) -> None:
        with self._resource_lock:
            if self._playback is not None and self._playback.stream_id == result.stream_id:
                self._playback = None
        self.state.record_playback(result)
        self.state.set_state(DeviceState.IDLE)
        log.info("playback finished: %s reason=%s frames=%d seq=%d",
                 result.stream_id, result.reason, result.frames_received, result.sequence_number)
        if result.error_code:
            self._try_send_json("device.error", {
                "code": result.error_code,
                "message": result.error_message or "playback error",
                "stream_id": result.stream_id,
            })
        self._try_send_json("audio.playback.finished", {
            "stream_id": result.stream_id,
            "reason": result.reason,
            "frames_received": result.frames_received,
            "bytes_received": result.bytes_received,
            "sequence_number": result.sequence_number,
            "audio_seconds": result.duration_s,
            "error": result.error_message,
        })
        self._try_send_json("device.status", self._status_payload())


def setup_logging(cfg: DeviceConfig) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(stream=sys.stderr)]
    if cfg.log_file:
        try:
            path = os.path.abspath(cfg.log_file)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            handlers.append(logging.FileHandler(path, encoding="utf-8"))
        except Exception as exc:
            print(f"warning: cannot open log file {cfg.log_file}: {exc}", file=sys.stderr)
    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def _check_mode(cfg: DeviceConfig) -> int:
    print(json.dumps(cfg.summary(), ensure_ascii=False, indent=2))
    info = query_duck_echo(cfg.control_socket, cfg.control_timeout_s)
    print("duck_echo:" + json.dumps(info, ensure_ascii=False))
    ok = bool(info.get("ok")) and not info.get("listening") and not info.get("music")
    print("ready:" + ("yes" if ok else "no"))
    return 0 if ok else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Microduck Audio Bridge (M1)")
    parser.add_argument("--config", default=None, help="path to config.yaml")
    parser.add_argument("--check", action="store_true", help="validate config + read-only duck-echo status and exit")
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    setup_logging(cfg)
    if args.check:
        return _check_mode(cfg)
    log.info("Audio Bridge starting; config summary: %s", json.dumps(cfg.summary(), ensure_ascii=False))
    bridge = DeviceBridge(cfg)

    def _stop(signum, _frame):
        log.info("signal %s received; shutting down", signum)
        bridge.request_shutdown()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _stop)
        except Exception:
            pass
    try:
        bridge.run_forever()
    except KeyboardInterrupt:
        bridge.request_shutdown()
    finally:
        bridge._cleanup_connection()
        log.info("Audio Bridge stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
