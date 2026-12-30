"""Safe robot skills exposed to the voice model.

Only head/neck gestures and the robot's own short sound are listed here.  The
model can never ask the bridge for gait, standing, sitting, kicking, rolling or
arbitrary motor commands.  Head gestures still go through robotd: the bridge
refuses them unless the robot is homed, upright and already running its
walking policy, and always returns the head to centre when a gesture ends.

The schemas are imported by the Qwen provider for ``session.update``.  The
executor is used by ``SessionManager`` when Qwen emits a function call.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from app.config import Settings
from app.core.device_manager import DeviceManager, DeviceOffline
from app.core import vision
from app.core.vision import VisionError

log = logging.getLogger(__name__)


def _no_args_tool(name: str, description: str) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            # Qwen-Audio-Realtime uses ordinary JSON Schema for parameters.
            "parameters": {"type": "object", "properties": {}},
        },
    }


SAFE_ROBOT_TOOL_SCHEMAS: list[dict[str, Any]] = [
    _no_args_tool(
        "quack",
        "让机器鸭通过自己的扬声器发出短促、真实的“嘎”声。"
        "当用户明确要求它嘎一声、叫一声、用鸭子叫声回应时，必须调用本工具，不要只用语音模仿“嘎”。",
    ),
    _no_args_tool(
        "nod",
        "让机器鸭把头部做一次真实的点头动作。"
        "当用户明确要求点头时调用本工具完成动作，不要只用语言回应；只动头部，不走动。",
    ),
    _no_args_tool(
        "shake_head",
        "让机器鸭把头部做一次真实的摇头动作。"
        "当用户明确要求摇头时调用本工具完成动作，不要只用语言回应；只动头部，不走动。",
    ),
    _no_args_tool(
        "look_forward",
        "把机器鸭的头和摄像头转回正前方。用户要求看前面、看正前方时调用本工具完成动作；只动头部，不走动。",
    ),
    _no_args_tool(
        "look_at_person",
        "查看摄像头当前视野，并让机器鸭把头转向视野中最大的一副人脸（通常是离它最近的人）。"
        "当用户明确要求“看看我”“看向我”“看着那个人”等时调用本工具完成动作；"
        "它只做视觉几何转向，不识别身份、不判断谁在说话；只动头部，不走动。",
    ),
]

SAFE_ROBOT_TOOL_NAMES: frozenset[str] = frozenset(
    item["function"]["name"] for item in SAFE_ROBOT_TOOL_SCHEMAS
)

# The model-facing name and the device-bridge skill name are the same for these
# tools.  ``move_head`` / ``look_at_person`` are deliberately not model tools
# until their own safety and vision paths are implemented.
_TOOL_TO_DEVICE_SKILL = {
    "quack": "quack",
    "nod": "nod",
    "shake_head": "shake_head",
    "look_forward": "look_forward",
}
_SKILL_TIMEOUT_S = {
    "quack": 6.0,
    "nod": 5.0,
    "shake_head": 5.0,
    "look_forward": 4.0,
}

# Bounded to keep one model turn from becoming an unintentional gesture loop.
MAX_TOOL_ROUNDS_PER_TURN = 4
MAX_TOOL_CALLS_PER_RESPONSE = 4

# look_at_person closed-loop parameters.  Sign conventions come from the
# shipped Studio mapping (LX right -> head_yaw negative; LY up -> head_pitch
# negative): positive yaw looks left, positive pitch looks down.  A face to the
# right of the image therefore needs negative yaw, and a face below centre
# needs positive pitch.  Keep steps small; the device clamps the absolute pose.
LOOK_MAX_MOVES = 4
LOOK_SETTLE_S = 0.30
LOOK_YAW_DEADBAND = 0.14
LOOK_PITCH_DEADBAND = 0.16
LOOK_YAW_SIGN = -1.0
LOOK_PITCH_SIGN = 1.0
LOOK_YAW_GAIN = 0.55
LOOK_PITCH_GAIN = 0.50
LOOK_MAX_YAW_STEP = 0.16
LOOK_MAX_PITCH_STEP = 0.12

_SUCCESS_MESSAGES = {
    "quack": "机器鸭发出了一声短促的“嘎”。",
    "nod": "机器鸭点了点头。",
    "shake_head": "机器鸭摇了摇头。",
    "look_forward": "机器鸭把头转回了正前方。",
    "look_at_person": "机器鸭转头看向了视野里的人。",
}
_ERROR_MESSAGES = {
    "device_offline": "Microduck 当前离线，这个技能没有执行。",
    "skill_timeout": "机器鸭没有及时确认动作完成，这个技能可能没有执行。",
    "robot_not_ready": "机器鸭还没有站稳、回过中并启动行走策略，所以没有转头。",
    "duck_echo_busy": "本地语音功能正在占用音频，暂时不能执行这个技能。",
    "audio_busy": "音频通道正在使用，没能在此时发出鸭叫。",
    "robot_unreachable": "连不上机器人的控制服务，技能没有执行。",
    "sound_refused": "机器人控制服务拒绝了鸭叫请求。",
    "no_person": "摄像头当前视野里没有看到人脸。",
    "person_lost": "转头之后暂时看不到那张脸了。",
    "camera_unavailable": "拿不到摄像头画面，技能没有执行。",
    "invalid_frame": "摄像头画面无法读取。",
    "vision_model_missing": "视觉模型缺失，无法寻找人脸。",
    "vision_dependency_missing": "视觉组件未安装，无法寻找人脸。",
    "vision_model_path": "视觉模型路径不可用，无法寻找人脸。",
    "vision_model_unreadable": "视觉模型无法读取，无法寻找人脸。",
    "vision_model_error": "视觉模型加载失败，无法寻找人脸。",
    "unknown_skill": "这个技能不在可用列表中。",
    "invalid_arguments": "技能参数不正确。",
    "invalid_device_result": "设备返回了无法识别的结果。",
    "skill_failed": "技能执行失败，动作没有完成。",
    "internal_error": "技能执行失败，动作没有完成。",
    "tool_limit": "本轮技能调用次数已达上限，这个技能没有执行。",
    "smoke_only": "技能没有执行。",
}


class RobotSkillExecutor:
    """Translate one validated model tool call into one device skill request."""

    def __init__(self, device_manager: DeviceManager, settings: Settings) -> None:
        self._device = device_manager
        self._settings = settings

    @staticmethod
    def _base(name: str) -> dict[str, Any]:
        return {"ok": False, "skill": name}

    def _error(self, name: str, code: str, message: str) -> dict[str, Any]:
        return {**self._base(name), "code": code, "message": message}

    def _localize(self, name: str, result: dict[str, Any]) -> dict[str, Any]:
        """Give the model one concise, truthful Chinese result per skill."""
        result = dict(result)
        code = result.get("code")
        if result.get("ok") is True:
            result["ok"] = True
            result["message"] = _SUCCESS_MESSAGES.get(
                name, str(result.get("message") or "技能已完成。")
            )
        else:
            result["ok"] = False
            replacement = _ERROR_MESSAGES.get(str(code)) if code else None
            if replacement:
                result["message"] = replacement
            elif not isinstance(result.get("message"), str) or not result["message"]:
                result["message"] = "技能没有执行。"
        result["skill"] = name
        result.pop("request_id", None)
        return result

    async def execute(self, name: str, arguments: Any = None) -> dict[str, Any]:
        """Execute an allow-listed skill and return a JSON-ready result.

        Errors are returned as data so the model can explain them to the user;
        they must not abort an otherwise healthy conversation.  Device loss is
        the one exception in practice: the session manager will also receive
        the device-disconnect callback and abort the turn.
        """
        if name not in SAFE_ROBOT_TOOL_NAMES:
            log.warning("model requested non-allow-listed robot skill: %s", name[:80])
            return self._error(name, "unknown_skill", "这个技能不在可用列表中。")
        if arguments is not None and not isinstance(arguments, dict):
            return self._error(name, "invalid_arguments", "技能参数格式不正确。")
        if name == "look_at_person":
            return self._localize(name, await self._look_at_person())
        device_skill = _TOOL_TO_DEVICE_SKILL.get(name)
        if device_skill is None:
            return self._error(name, "unknown_skill", "这个技能不在可用列表中。")

        try:
            result = await self._device.send_safe_skill(
                device_skill,
                dict(arguments or {}),
                timeout_s=_SKILL_TIMEOUT_S.get(device_skill, 6.0),
            )
        except DeviceOffline as exc:
            log.warning("robot skill %s aborted: device offline", name)
            return self._localize(
                name,
                self._error(name, "device_offline", "Microduck 当前不在线，技能没有执行。"),
            )
        except asyncio.TimeoutError:
            log.warning("robot skill %s timed out", name)
            return self._localize(
                name,
                self._error(name, "skill_timeout", "机器鸭没有及时确认动作完成。"),
            )
        except Exception as exc:
            log.warning("robot skill %s failed: %s", name, type(exc).__name__)
            return self._localize(
                name,
                self._error(name, "skill_failed", "技能执行失败，请稍后再试。"),
            )

        if not isinstance(result, dict):
            return self._localize(
                name,
                self._error(name, "invalid_device_result", "设备返回了无法识别的结果。"),
            )
        result = dict(result)
        result.pop("request_id", None)
        # Keep the context sent back to the model small and bounded.
        for key in ("message", "detail"):
            value = result.get(key)
            if isinstance(value, str) and len(value) > 500:
                result[key] = value[:500]
        result.setdefault("skill", name)
        result.setdefault("ok", False)
        log.info(
            "robot skill %s finished: ok=%s code=%s",
            name,
            bool(result.get("ok")),
            result.get("code"),
        )
        return self._localize(name, result)

    # ---------- look_at_person ----------
    async def _move_head_target(self, delta_yaw: float, delta_pitch: float) -> dict[str, Any]:
        deltas = {
            "delta_yaw": max(-LOOK_MAX_YAW_STEP, min(LOOK_MAX_YAW_STEP, delta_yaw)),
            "delta_pitch": max(-LOOK_MAX_PITCH_STEP, min(LOOK_MAX_PITCH_STEP, delta_pitch)),
        }
        try:
            return await self._device.send_safe_skill("move_head", deltas, timeout_s=4.0)
        except asyncio.TimeoutError:
            return {"ok": False, "code": "skill_timeout", "message": "头部动作超时。"}
        except DeviceOffline:
            return {"ok": False, "code": "device_offline", "message": "Microduck 当前离线。"}
        except Exception as exc:
            log.warning("look_at_person head move failed: %s", type(exc).__name__)
            return {"ok": False, "code": "skill_failed", "message": "头部动作执行失败。"}

    async def _look_at_person(self) -> dict[str, Any]:
        url = vision.camera_frame_url(
            self._settings.microduck_camera_url, self._device.remote_host
        )
        if not url:
            return self._error(
                "look_at_person", "camera_unavailable", "没有可用的摄像头地址。"
            )

        moved = False
        last_face = None
        for step in range(LOOK_MAX_MOVES + 1):
            try:
                png = await asyncio.to_thread(vision.fetch_camera_png, url)
                analysis = await asyncio.to_thread(vision.detect_faces_in_png, png)
            except VisionError as exc:
                log.warning("look_at_person vision failed: code=%s", exc.code)
                return self._error("look_at_person", exc.code, exc.message)
            faces = analysis.get("faces") or []
            face = vision.select_largest_face(faces)
            if face is None:
                if not moved:
                    return self._error(
                        "look_at_person", "no_person",
                        "摄像头当前视野里没有看到人脸。",
                    )
                log.info("look_at_person lost the face after a head move (step=%d)", step)
                return self._error(
                    "look_at_person", "person_lost",
                    "转头之后暂时看不到那张脸了。",
                )
            last_face = face
            dx, dy = vision.face_error(face, analysis["width"], analysis["height"])
            log.info(
                "look_at_person step=%d faces=%d dx=%.3f dy=%.3f score=%.2f",
                step, len(faces), dx, dy, float(face.get("score", 0.0)),
            )
            centered = (
                abs(dx) <= LOOK_YAW_DEADBAND and abs(dy) <= LOOK_PITCH_DEADBAND
            )
            if centered:
                if not moved:
                    # A zero move is also the readiness check: robotd must be
                    # upright/homed with its policy running before we claim the
                    # robot looked at someone.
                    check = await self._move_head_target(0.0, 0.0)
                    if not check.get("ok"):
                        return self._error(
                            "look_at_person",
                            str(check.get("code") or "robot_not_ready"),
                            str(check.get("message") or "机器人还不能转头。"),
                        )
                log.info("look_at_person centered after %d move(s)", step)
                return {
                    "ok": True,
                    "skill": "look_at_person",
                    "centered": True,
                    "moves": step,
                    "message": "the robot is looking toward the visible person",
                }
            if step >= LOOK_MAX_MOVES:
                break
            delta_yaw = LOOK_YAW_SIGN * LOOK_YAW_GAIN * dx
            delta_pitch = LOOK_PITCH_SIGN * LOOK_PITCH_GAIN * dy
            move = await self._move_head_target(delta_yaw, delta_pitch)
            if not move.get("ok"):
                return self._error(
                    "look_at_person",
                    str(move.get("code") or "robot_not_ready"),
                    str(move.get("message") or "机器人还不能转头。"),
                )
            moved = True
            await asyncio.sleep(LOOK_SETTLE_S)

        # A face is still visible after the bounded number of small corrections.
        # Keep the acknowledged pose and report approximate rather than fail a
        # normal "look toward me" when the face is merely a bit off-centre.
        log.info(
            "look_at_person finished without full centring (moves=%d, score=%.2f)",
            LOOK_MAX_MOVES, float((last_face or {}).get("score", 0.0)),
        )
        return {
            "ok": True,
            "skill": "look_at_person",
            "centered": False,
            "moves": LOOK_MAX_MOVES,
            "message": "the robot turned toward the visible person",
        }
