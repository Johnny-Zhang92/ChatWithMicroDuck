"""Device-side unit tests for the allow-listed non-locomotion robot skills."""
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from audio_bridge.robot_skills import (  # noqa: E402
    HEAD_ZERO,
    SafeRobotSkillService,
    clamp_head_target,
    head_frame,
    head_seconds,
)


class FakeClock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        return self.value

    def sleep(self, seconds):
        self.value += max(0.0, seconds)


class FakeRobot:
    def __init__(self):
        self.calls = []
        self.notifications = []
        self.closed = False
        self.responses = {
            "robot.policies": {"sitting": False, "homed": True},
            "robot.busStatus": {
                "phase": "control",
                "mode": "motion",
                "homed": True,
                "policy_enabled": True,
                "native": {"torque_state_confirmed": True},
            },
            "robot.sound": {"accepted": True},
        }

    def call(self, method, params=None):
        self.calls.append((method, dict(params or {})))
        response = self.responses[method]
        if isinstance(response, Exception):
            raise response
        return dict(response)

    def notify(self, method, params=None):
        self.notifications.append((method, dict(params or {})))

    def close(self):
        self.closed = True


def make_service(robot, clock, **kwargs):
    return SafeRobotSkillService(
        robot=robot,
        send_result=kwargs.pop("send_result", lambda _payload: None),
        clock=clock,
        sleep=clock.sleep,
        **kwargs,
    )


class SafeRobotSkillTests(unittest.TestCase):
    def test_clamp_head_target_and_animation_bounds(self):
        target = clamp_head_target(9.0, 9.0, -9.0, -9.0)
        self.assertLessEqual(abs(target["neck_pitch"]), 0.25)
        self.assertEqual(target["head_pitch"], 0.5)
        self.assertEqual(target["head_yaw"], -0.6)
        self.assertEqual(target["head_roll"], -0.4)
        with self.assertRaises(ValueError):
            clamp_head_target(0.0, float("nan"), 0.0)
        with self.assertRaises(ValueError):
            clamp_head_target(0.0, True, 0.0)
        self.assertAlmostEqual(head_seconds("nod"), 1.4)
        self.assertAlmostEqual(head_seconds("shake_head"), 1.6)
        self.assertEqual(head_frame("nod", 0.0), HEAD_ZERO)
        self.assertEqual(head_frame("shake_head", 0.0)["head_yaw"], 0.0)

    def test_nod_requires_ready_policy_and_ends_at_centre(self):
        robot = FakeRobot()
        clock = FakeClock()
        service = make_service(robot, clock, duck_echo_guard=lambda: (True, ""))
        result = service._execute("nod", {})
        self.assertTrue(result["ok"])
        self.assertEqual(result["skill"], "nod")
        # Only state reads on robotd's request path; no walk/stand/skill call.
        self.assertEqual(
            [method for method, _ in robot.calls],
            ["robot.policies", "robot.busStatus"],
        )
        self.assertTrue(robot.notifications)
        self.assertTrue(all(method == "robot.head" for method, _ in robot.notifications))
        self.assertEqual(robot.notifications[-1][1], HEAD_ZERO)
        pitches = [p.get("head_pitch", 0.0) for _, p in robot.notifications]
        self.assertTrue(max(pitches) > 0.4)
        self.assertTrue(min(pitches) < -0.4)
        self.assertLessEqual(max(abs(p) for p in pitches), 0.5)

    def test_nod_refused_when_policy_not_running(self):
        robot = FakeRobot()
        robot.responses["robot.busStatus"]["policy_enabled"] = False
        service = make_service(robot, FakeClock(), duck_echo_guard=lambda: (True, ""))
        result = service._execute("nod", {})
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "robot_not_ready")
        self.assertEqual(robot.notifications, [])

    def test_skills_refused_when_duck_echo_not_idle(self):
        robot = FakeRobot()
        service = make_service(
            robot, FakeClock(), duck_echo_guard=lambda: (False, "duck-echo is listening")
        )
        result = service._execute("nod", {})
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "duck_echo_busy")
        self.assertEqual(robot.calls, [])
        self.assertEqual(robot.notifications, [])

    def test_quack_uses_short_chirp_and_audio_idle_gate(self):
        robot = FakeRobot()
        clock = FakeClock()
        service = make_service(
            robot,
            clock,
            duck_echo_guard=lambda: (True, ""),
            audio_idle=lambda: True,
        )
        result = service._execute("quack", {})
        self.assertTrue(result["ok"])
        self.assertEqual(robot.calls, [("robot.sound", {"tag": "chirp"})])
        self.assertGreaterEqual(clock(), 0.9)
        self.assertEqual(robot.notifications, [])

        robot2 = FakeRobot()
        service2 = make_service(
            robot2, FakeClock(), duck_echo_guard=lambda: (True, ""),
            audio_idle=lambda: False,
        )
        result = service2._execute("quack", {})
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "audio_busy")
        self.assertEqual(robot2.calls, [])

    def test_move_head_tracks_bounded_relative_target_and_close_centres(self):
        robot = FakeRobot()
        service = make_service(robot, FakeClock(), duck_echo_guard=lambda: (True, ""))
        result = service._execute("move_head", {"delta_yaw": 0.2, "delta_pitch": 0.1})
        self.assertTrue(result["ok"])
        self.assertAlmostEqual(result["head_yaw"], 0.2)
        self.assertAlmostEqual(result["head_pitch"], 0.1)
        result = service._execute("move_head", {"delta_yaw": 9.0, "delta_pitch": -9.0})
        self.assertAlmostEqual(result["head_yaw"], 0.6)
        self.assertAlmostEqual(result["head_pitch"], -0.5)
        self.assertTrue(result["ok"])
        service.close()
        self.assertEqual(robot.notifications[-1][1], HEAD_ZERO)
        self.assertTrue(robot.closed)

    def test_unknown_skill_and_invalid_move_arguments_are_refused(self):
        robot = FakeRobot()
        service = make_service(robot, FakeClock(), duck_echo_guard=lambda: (True, ""))
        self.assertEqual(service._execute("walk", {})["code"], "unknown_skill")
        self.assertEqual(
            service._execute("move_head", {"delta_yaw": "left"})["code"],
            "invalid_arguments",
        )
        self.assertEqual(robot.notifications, [])

    def test_worker_thread_submits_and_returns_a_bounded_skill_result(self):
        robot = FakeRobot()
        clock = FakeClock()
        results = []
        done = threading.Event()

        def collect(payload):
            results.append(payload)
            done.set()

        service = make_service(
            robot,
            clock,
            duck_echo_guard=lambda: (True, ""),
            audio_idle=lambda: True,
            send_result=collect,
        )
        service.start()
        try:
            self.assertTrue(service.submit("req-1", "nod", {}))
            self.assertTrue(done.wait(3.0), "worker did not return a skill result")
        finally:
            service.close()
        self.assertEqual(results[0]["request_id"], "req-1")
        self.assertTrue(results[0]["ok"])
        self.assertEqual(results[0]["skill"], "nod")
        self.assertTrue(robot.closed)
        self.assertEqual(robot.notifications[-1][1], HEAD_ZERO)
        self.assertFalse(service.submit("req-2", "nod", {}))


if __name__ == "__main__":
    unittest.main()
