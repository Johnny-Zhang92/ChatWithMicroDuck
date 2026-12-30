import asyncio
import json

import pytest

from app.config import Settings
from app.core import robot_skills, vision
from app.core.device_manager import DeviceOffline
from app.core.robot_skills import RobotSkillExecutor
from app.core.session_manager import LiveSession, SessionManager, Turn
from app.models.events import ProviderEvent, ProviderEventType
from app.models.session import SessionState
from app.providers.base import BaseProvider
from app.providers.manager import ProviderManager


class FakeSkillDevice:
    def __init__(self):
        self.online = True
        self.remote_host = "192.0.2.10"
        self.calls = []
        self.result = {"ok": True, "message": "done"}
        self.exc = None

    async def send_safe_skill(self, skill, arguments=None, timeout_s=8.0):
        self.calls.append((skill, dict(arguments or {}), timeout_s))
        if self.exc is not None:
            raise self.exc
        return dict(self.result)


def test_robot_tool_mapping_is_strictly_non_locomotion():
    async def run():
        device = FakeSkillDevice()
        executor = RobotSkillExecutor(device, Settings())
        result = await executor.execute("nod", {})
        assert result["ok"] is True
        assert result["skill"] == "nod"
        assert device.calls == [("nod", {}, 5.0)]

        rejected = await executor.execute("walk", {})
        assert rejected["ok"] is False
        assert rejected["code"] == "unknown_skill"
        assert len(device.calls) == 1

    asyncio.run(run())


def test_robot_tool_removes_request_id_and_reports_offline():
    async def run():
        device = FakeSkillDevice()
        device.result = {"request_id": "r1", "ok": True, "skill": "quack",
                         "message": "the robot quacked"}
        executor = RobotSkillExecutor(device, Settings())
        result = await executor.execute("quack", None)
        assert result == {
            "ok": True,
            "skill": "quack",
            "message": "机器鸭发出了一声短促的“嘎”。",
        }

        device.exc = DeviceOffline("offline")
        result = await executor.execute("shake_head", {})
        assert result["ok"] is False
        assert result["code"] == "device_offline"

    asyncio.run(run())


def test_robot_tool_rejects_non_object_arguments_and_handles_timeout():
    async def run():
        device = FakeSkillDevice()
        executor = RobotSkillExecutor(device, Settings())
        result = await executor.execute("nod", ["not", "an", "object"])
        assert result["code"] == "invalid_arguments"
        assert device.calls == []

        device.exc = asyncio.TimeoutError()
        result = await executor.execute("look_forward", {})
        assert result["ok"] is False
        assert result["code"] == "skill_timeout"

    asyncio.run(run())


def _face(cx, cy):
    return {"cx": cx, "cy": cy, "w": 100, "h": 100, "score": 0.9}


def test_look_at_person_moves_head_toward_face_then_centers(monkeypatch):
    async def run():
        frames = [
            {"width": 720, "height": 1280, "faces": [_face(540, 640)]},
            {"width": 720, "height": 1280, "faces": [_face(360, 640)]},
        ]
        monkeypatch.setattr(robot_skills.vision, "fetch_camera_png", lambda url: b"frame")
        monkeypatch.setattr(
            robot_skills.vision, "detect_faces_in_png", lambda png: frames.pop(0)
        )
        monkeypatch.setattr(robot_skills, "LOOK_SETTLE_S", 0.0)
        device = FakeSkillDevice()
        device.result = {"ok": True, "skill": "move_head"}
        executor = RobotSkillExecutor(device, Settings())
        result = await executor.execute("look_at_person", {})
        assert result["ok"] is True
        assert result["centered"] is True
        assert result["moves"] == 1
        assert device.calls[0][0] == "move_head"
        # Face to the right -> negative yaw. Step is clamped conservatively.
        assert device.calls[0][1] == {"delta_yaw": -0.16, "delta_pitch": 0.0}
        assert len(device.calls) == 1

    asyncio.run(run())


def test_look_at_person_checks_robot_ready_when_already_centered(monkeypatch):
    async def run():
        monkeypatch.setattr(robot_skills.vision, "fetch_camera_png", lambda url: b"frame")
        monkeypatch.setattr(
            robot_skills.vision, "detect_faces_in_png",
            lambda png: {"width": 720, "height": 1280, "faces": [_face(360, 640)]},
        )
        device = FakeSkillDevice()
        device.result = {"ok": False, "code": "robot_not_ready",
                         "message": "robot is not upright and homed"}
        executor = RobotSkillExecutor(device, Settings())
        result = await executor.execute("look_at_person", {})
        assert result["ok"] is False
        assert result["code"] == "robot_not_ready"
        assert device.calls == [("move_head", {"delta_yaw": 0.0, "delta_pitch": 0.0}, 4.0)]

    asyncio.run(run())


def test_look_at_person_without_face_does_not_move(monkeypatch):
    async def run():
        monkeypatch.setattr(robot_skills.vision, "fetch_camera_png", lambda url: b"frame")
        monkeypatch.setattr(
            robot_skills.vision, "detect_faces_in_png",
            lambda png: {"width": 720, "height": 1280, "faces": []},
        )
        device = FakeSkillDevice()
        executor = RobotSkillExecutor(device, Settings())
        result = await executor.execute("look_at_person", {})
        assert result["ok"] is False
        assert result["code"] == "no_person"
        assert device.calls == []

    asyncio.run(run())


class FakeProvider(BaseProvider):
    name = "fake-qwen"

    def __init__(self):
        super().__init__()
        self.tool_outputs = []

    async def connect(self):
        pass

    async def start_session(self, session_id):
        self._session_id = session_id

    async def send_audio(self, pcm, sequence_number):
        pass

    async def finish_input(self):
        pass

    async def close(self):
        pass

    def status(self):
        return {}

    async def send_tool_results(self, outputs):
        self.tool_outputs.append(outputs)


class FakeUI:
    async def broadcast_event(self, type_, payload=None):
        pass


def test_session_turns_tool_calls_into_outputs_and_blocks_unknown_skills():
    async def run():
        settings = Settings()
        device = FakeSkillDevice()
        provider = FakeProvider()
        manager = SessionManager(settings, device, None, FakeUI(), ProviderManager(settings))
        live = LiveSession(
            session_id="s", provider=provider, provider_name="fake-qwen", simulated=False
        )
        turn = Turn(stream_id="cap-1", playback_stream_id="pb-1")
        live.turn = turn
        live.state = SessionState.PROCESSING
        manager._session = live

        ev = ProviderEvent(
            type=ProviderEventType.TOOL_CALLS,
            session_id="s",
            metadata={"tool_calls": [
                {"call_id": "call_1", "name": "nod", "arguments": "{}"},
                {"call_id": "call_2", "name": "walk", "arguments": "{}"},
            ]},
        )
        await manager._handle_provider_event(live, ev)
        assert device.calls == [("nod", {}, 5.0)]
        assert len(provider.tool_outputs) == 1
        outputs = provider.tool_outputs[0]
        assert [o["call_id"] for o in outputs] == ["call_1", "call_2"]
        parsed = {o["call_id"]: json.loads(o["output"]) for o in outputs}
        assert parsed["call_1"]["ok"] is True
        assert parsed["call_1"]["skill"] == "nod"
        assert parsed["call_1"]["message"] == "机器鸭点了点头。"
        assert parsed["call_2"]["ok"] is False
        assert parsed["call_2"]["code"] == "unknown_skill"
        assert parsed["call_2"]["message"] == "这个技能不在可用列表中。"
        assert live.turn.tool_rounds == 1
        assert live.state is SessionState.PROCESSING

    asyncio.run(run())


def test_camera_frame_url_uses_peer_or_override():
    assert vision.camera_frame_url("", "192.168.1.111") == "http://192.168.1.111:8080/frame"
    assert vision.camera_frame_url("", "fe80::1") == "http://[fe80::1]:8080/frame"
    assert vision.camera_frame_url("", None) == ""
    assert vision.camera_frame_url("http://override/frame", "192.168.1.111") == "http://override/frame"


def test_face_detector_loads_from_non_ascii_project_path_without_faces():
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    blank = np.zeros((1280, 720, 3), dtype=np.uint8)
    ok, encoded = cv2.imencode(".png", blank)
    assert ok
    analysis = vision.detect_faces_in_png(encoded.tobytes())
    assert (analysis["width"], analysis["height"]) == (720, 1280)
    assert analysis["faces"] == []
