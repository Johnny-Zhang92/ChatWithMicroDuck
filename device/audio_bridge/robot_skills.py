"""Tiny, allow-listed robotd skills for the audio bridge.

The bridge remains the only owner of the ALSA microphone/speaker.  This module
adds a deliberately narrow control surface on top of robotd's existing
JSON-RPC socket: short head gestures, gaze/forward positioning, and the robot's
own short chirp.  It never asks robotd to walk, stand, sit, kick, roll, exert
joints, or change a policy; those are not in the allow-list.

Head targets are only sent while robotd is already upright, homed, and running
its walking policy.  The bridge refuses instead of starting a policy itself.
Every gesture ends by writing the centre head target, and shutdown/disconnect
also tries to centre the head if this bridge moved it.

Device runtime dependencies stay standard-library only.
"""
from __future__ import annotations

import json
import logging
import math
import queue
import socket
import threading
import time
from typing import Any, Callable

log = logging.getLogger("audio_bridge.robot_skills")

ROBOTD_SOCKET = "/run/robotd.sock"
HEAD_TICK_S = 0.04                       # 25 Hz, same cadence as the duck's built-in gestures
NOD_AMP, NOD_PERIOD_S, NOD_TIMES = 0.5, 0.7, 2
SHAKE_AMP, SHAKE_PERIOD_S, SHAKE_TIMES = 0.6, 0.8, 2
HEAD_ZERO = {"neck_pitch": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "head_roll": 0.0}
MAX_HEAD_YAW = 0.6
MAX_HEAD_PITCH = 0.5
QUACK_SOUND_TAG = "chirp"
QUACK_WAIT_S = 0.9
MAX_PENDING = 8

ALLOWED_SKILLS = frozenset({
    "quack",
    "nod",
    "shake_head",
    "look_forward",
    # Internal skill used by the backend's look-at-person orchestration.  It is
    # not exposed as a model-callable tool and is clamped to small head angles.
    "move_head",
})


class RobotLinkError(RuntimeError):
    pass


class SkillRefused(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def clamp_head_target(neck_pitch: Any, head_pitch: Any, head_yaw: Any, head_roll: Any = 0.0) -> dict[str, float]:
    """Return a bounded robot.head notification payload.

    The values are the same intent-scale angles used by the robot's own
    duck-echo gestures (the policy layer still clamps and smooths them).
    """
    def number(value: Any) -> float:
        if isinstance(value, bool):
            raise ValueError("boolean is not a head angle")
        value = float(value)
        if not math.isfinite(value):
            raise ValueError("head angle must be finite")
        return value

    return {
        "neck_pitch": max(-0.25, min(0.25, number(neck_pitch))),
        "head_pitch": max(-MAX_HEAD_PITCH, min(MAX_HEAD_PITCH, number(head_pitch))),
        "head_yaw": max(-MAX_HEAD_YAW, min(MAX_HEAD_YAW, number(head_yaw))),
        "head_roll": max(-0.4, min(0.4, number(head_roll))),
    }


def head_seconds(command: str) -> float:
    if command == "nod":
        return NOD_PERIOD_S * NOD_TIMES
    if command == "shake_head":
        return SHAKE_PERIOD_S * SHAKE_TIMES
    return 0.0


def head_frame(command: str, elapsed: float) -> dict[str, float] | None:
    if command == "nod":
        pitch = NOD_AMP * math.sin(2 * math.pi * elapsed / NOD_PERIOD_S)
        return {"neck_pitch": 0.0, "head_pitch": pitch, "head_yaw": 0.0, "head_roll": 0.0}
    if command == "shake_head":
        yaw = SHAKE_AMP * math.sin(2 * math.pi * elapsed / SHAKE_PERIOD_S)
        return {"neck_pitch": 0.0, "head_pitch": 0.0, "head_yaw": yaw, "head_roll": 0.0}
    return None


class RobotLink:
    """Minimal robotd JSON-RPC client over its local Unix socket.

    Calls open a short-lived connection and wait for one response.  Notifications
    (``robot.head``) use a persistent connection and never wait for an answer.
    This mirrors the contract used by the shipped duck-echo voice commands.
    """

    def __init__(self, path: str = ROBOTD_SOCKET, timeout: float = 1.5,
                 opener: Callable[[], socket.socket] | None = None) -> None:
        self.path = path
        self.timeout = timeout
        self._opener = opener or (lambda: socket.socket(socket.AF_UNIX, socket.SOCK_STREAM))
        self._notify_socket: socket.socket | None = None
        self._notify_lock = threading.Lock()

    def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        line = (json.dumps(
            {"jsonrpc": "2.0", "method": method, "params": params or {}},
            separators=(",", ":"),
        ) + "\n").encode("utf-8")
        with self._notify_lock:
            for attempt in (1, 2):
                try:
                    if self._notify_socket is None:
                        client = self._opener()
                        self._notify_socket = client
                        client.settimeout(self.timeout)
                        client.connect(self.path)
                    self._notify_socket.sendall(line)
                    return
                except OSError as exc:
                    self._close_notify()
                    if attempt == 2:
                        raise RobotLinkError(f"robotd notify failed: {type(exc).__name__}") from exc

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        request = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
        try:
            with self._opener() as client:
                client.settimeout(self.timeout)
                client.connect(self.path)
                client.sendall((json.dumps(request) + "\n").encode("utf-8"))
                with client.makefile("rb") as stream:
                    response = stream.readline(1024 * 1024 + 1)
        except OSError as exc:
            raise RobotLinkError(f"robotd {method} failed: {type(exc).__name__}") from exc
        if not response or len(response) > 1024 * 1024:
            raise RobotLinkError("invalid or oversized robotd response")
        try:
            result = json.loads(response.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise RobotLinkError("robotd returned invalid JSON") from exc
        if not isinstance(result, dict) or result.get("id") != 1 or "error" in result:
            raise RobotLinkError("robotd refused " + method)
        data = result.get("result")
        if not isinstance(data, dict):
            raise RobotLinkError("robotd returned an unexpected result for " + method)
        return data

    def _close_notify(self) -> None:
        sock, self._notify_socket = self._notify_socket, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def close(self) -> None:
        with self._notify_lock:
            self._close_notify()


class SafeRobotSkillService:
    """Serial, stoppable worker that executes the allow-listed bridge skills.

    ``send_result`` receives one JSON-ready payload per accepted request.  The
    service never sends a result after ``close()``; a cancelled gesture still
    centres the head before the worker exits.
    """

    def __init__(
        self,
        *,
        send_result: Callable[[dict[str, Any]], Any],
        duck_echo_guard: Callable[[], tuple[bool, str]] | None = None,
        audio_idle: Callable[[], bool] | None = None,
        robot: Any | None = None,
        robot_path: str = ROBOTD_SOCKET,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._send_result = send_result
        self._duck_echo_guard = duck_echo_guard
        self._audio_idle = audio_idle
        self._robot = robot if robot is not None else RobotLink(robot_path)
        self._clock = clock
        self._sleep = sleep
        self._queue: queue.Queue[tuple[str, str, dict[str, Any]] | None] = queue.Queue(MAX_PENDING)
        self._stop = threading.Event()
        self._closed = threading.Event()
        self._thread: threading.Thread | None = None
        self._head_touched = False
        # Best-effort tracked target for relative visual-servo nudges.  The
        # robot's built-in gestures always finish at centre, so zero is the
        # sensible default until this service moves the head itself.
        self._head_yaw = 0.0
        self._head_pitch = 0.0

    # ---------- lifecycle ----------
    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._closed.clear()
        self._thread = threading.Thread(
            target=self._worker, name="safe-robot-skills", daemon=True
        )
        self._thread.start()

    def submit(self, request_id: str, skill: str, arguments: dict[str, Any]) -> bool:
        if self._stop.is_set() or self._closed.is_set():
            return False
        if self._thread is None or not self._thread.is_alive():
            return False
        try:
            self._queue.put_nowait((request_id, skill, arguments))
            return True
        except queue.Full:
            return False

    def close(self) -> None:
        if self._closed.is_set():
            return
        self._stop.set()
        self._drain_queue()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=3.0)
        # Always try to centre when this bridge moved the head, even if the
        # worker was mid-gesture or the socket was already gone.
        self._centre_head_if_touched()
        try:
            self._robot.close()
        except Exception:
            log.debug("error closing robotd link", exc_info=True)
        self._closed.set()

    def _drain_queue(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    # ---------- worker ----------
    def _worker(self) -> None:
        while not self._stop.is_set():
            try:
                task = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue
            if task is None:
                continue
            request_id, skill, arguments = task
            try:
                result = self._execute(skill, arguments)
            except Exception as exc:  # last-resort: never kill the worker
                log.exception("safe robot skill crashed: %s", skill)
                result = {
                    "ok": False, "skill": skill, "code": "internal_error",
                    "message": f"skill internal error: {type(exc).__name__}",
                }
            result["request_id"] = request_id
            result.setdefault("skill", skill)
            if not self._stop.is_set():
                try:
                    self._send_result(result)
                except Exception:
                    log.debug("could not send skill result", exc_info=True)
            # The stop flag is checked while gestures sleep, so close() should
            # not wait for a full multi-second gesture to finish naturally.
            if self._stop.is_set():
                break

    def _execute(self, skill: str, arguments: dict[str, Any]) -> dict[str, Any]:
        started = self._clock()
        base: dict[str, Any] = {"ok": False, "skill": skill}
        try:
            if skill not in ALLOWED_SKILLS:
                raise SkillRefused("unknown_skill", "skill is not allow-listed")
            if not isinstance(arguments, dict):
                raise SkillRefused("invalid_arguments", "arguments must be an object")
            if self._duck_echo_guard is not None:
                ok, reason = self._duck_echo_guard()
                if not ok:
                    raise SkillRefused("duck_echo_busy", reason or "duck-echo is not idle")
            if skill == "quack":
                return self._execute_quack(started)
            return self._execute_head(skill, arguments, started)
        except SkillRefused as exc:
            log.info("refused skill %s: %s", skill, exc.code)
            return {**base, "ok": False, "code": exc.code, "message": exc.message}
        except RobotLinkError as exc:
            log.warning("robotd unavailable for skill %s: %s", skill, exc)
            return {**base, "ok": False, "code": "robot_unreachable",
                    "message": "robotd is unavailable"}
        except (TypeError, ValueError) as exc:
            return {**base, "ok": False, "code": "invalid_arguments",
                    "message": f"invalid arguments: {exc}"}

    # ---------- skills ----------
    def _execute_quack(self, started: float) -> dict[str, Any]:
        if self._audio_idle is not None and not self._audio_idle():
            raise SkillRefused("audio_busy", "bridge audio is in use; quack skipped")
        result = self._robot.call("robot.sound", {"tag": QUACK_SOUND_TAG})
        if result.get("accepted") is not True:
            raise SkillRefused("sound_refused",
                               str(result.get("reason") or "robotd refused robot.sound"))
        self._wait(QUACK_WAIT_S)
        return {
            "ok": True, "skill": "quack",
            "message": "the robot quacked",
            "duration_ms": int(round((self._clock() - started) * 1000)),
        }

    def _execute_head(self, skill: str, arguments: dict[str, Any], started: float) -> dict[str, Any]:
        if not self._head_ready():
            raise SkillRefused(
                "robot_not_ready",
                "robot must be upright, homed, not sitting and running its walking policy",
            )
        if skill == "look_forward":
            self._robot.notify("robot.head", dict(HEAD_ZERO))
            self._head_yaw = 0.0
            self._head_pitch = 0.0
            self._head_touched = False
            return {
                "ok": True, "skill": skill, "message": "the robot faces forward",
                "duration_ms": int(round((self._clock() - started) * 1000)),
            }
        if skill in ("nod", "shake_head"):
            self._play_head(skill)
            return {
                "ok": True, "skill": skill,
                "message": "the robot nodded" if skill == "nod" else "the robot shook its head",
                "duration_ms": int(round((self._clock() - started) * 1000)),
            }
        if skill == "move_head":
            delta_yaw = arguments.get("delta_yaw", 0.0)
            delta_pitch = arguments.get("delta_pitch", 0.0)
            target = clamp_head_target(
                0.0,
                self._head_pitch + float(delta_pitch),
                self._head_yaw + float(delta_yaw),
                0.0,
            )
            self._robot.notify("robot.head", target)
            self._head_yaw = target["head_yaw"]
            self._head_pitch = target["head_pitch"]
            self._head_touched = True
            return {
                "ok": True, "skill": skill, "message": "head target applied",
                "head_yaw": self._head_yaw, "head_pitch": self._head_pitch,
                "duration_ms": int(round((self._clock() - started) * 1000)),
            }
        raise SkillRefused("unknown_skill", "unsupported head skill")

    def _head_ready(self) -> bool:
        """Strict preconditions for sending any robot.head notification."""
        try:
            policies = self._robot.call("robot.policies")
            bus = self._robot.call("robot.busStatus")
        except RobotLinkError:
            raise
        if not isinstance(policies, dict) or not isinstance(bus, dict):
            raise SkillRefused("robot_not_ready", "robot state unavailable")
        if not isinstance(policies.get("sitting"), bool):
            raise SkillRefused("robot_not_ready", "could not read sitting state")
        if bus.get("phase") != "control" or bus.get("mode") != "motion":
            raise SkillRefused("robot_not_ready", "robot is not in motion control mode")
        torque = bus.get("native", {}).get("torque_state_confirmed") is True
        homed = policies.get("homed") is True or bus.get("homed") is True
        if not torque or not homed:
            raise SkillRefused("robot_not_ready", "robot is not upright and homed")
        if policies.get("sitting"):
            raise SkillRefused("robot_not_ready", "robot is sitting")
        if bus.get("policy_enabled") is not True:
            raise SkillRefused("robot_not_ready", "walking policy is not running")
        return True

    def _play_head(self, command: str) -> None:
        total = max(0.2, float(head_seconds(command)))
        start = self._clock()
        try:
            while not self._stop.is_set():
                elapsed = self._clock() - start
                if elapsed >= total:
                    break
                self._robot.notify("robot.head", head_frame(command, elapsed) or dict(HEAD_ZERO))
                remaining = total - (self._clock() - start)
                if remaining <= 1e-6:
                    break
                self._sleep(min(HEAD_TICK_S, remaining))
        finally:
            # The head target latches in robotd; never leave a nod/shake pose
            # behind, even when interrupted by disconnect or an exception.
            try:
                self._robot.notify("robot.head", dict(HEAD_ZERO))
            except Exception:
                log.debug("could not centre head after gesture", exc_info=True)
            self._head_yaw = 0.0
            self._head_pitch = 0.0
            self._head_touched = False

    def _wait(self, seconds: float) -> None:
        deadline = self._clock() + seconds
        while not self._stop.is_set():
            remaining = deadline - self._clock()
            if remaining <= 0:
                return
            self._sleep(min(0.05, remaining))

    def _centre_head_if_touched(self) -> None:
        if not self._head_touched:
            return
        try:
            self._robot.notify("robot.head", dict(HEAD_ZERO))
        except Exception:
            log.debug("could not centre head on close", exc_info=True)
        finally:
            self._head_yaw = 0.0
            self._head_pitch = 0.0
            self._head_touched = False
