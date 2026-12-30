import asyncio
import json

import pytest

from app.config import Settings
from app.core.device_manager import DeviceManager, DeviceOffline
from app.models.events import DeviceToServer, ServerToDevice, make_message


class FakeUI:
    async def broadcast_event(self, type_, payload=None):
        pass


class FakeDeviceConnection:
    def __init__(self) -> None:
        self.alive = True
        self.device_id = "duck-test"
        self.info = {}
        self.last_seen = 0.0
        self.remote_host = "192.0.2.25"
        self.sent = []

    async def send_json(self, type_, payload=None):
        self.sent.append((type_, dict(payload or {})))


async def _wait_for_sent(conn, timeout=1.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not conn.sent:
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("skill.execute was not sent")
        await asyncio.sleep(0.005)


def test_send_safe_skill_round_trip_through_message_router():
    async def run():
        manager = DeviceManager(Settings(device_token="t"), FakeUI())
        conn = FakeDeviceConnection()
        manager._conn = conn
        task = asyncio.create_task(manager.send_safe_skill("nod", {}, timeout_s=2.0))
        await _wait_for_sent(conn)
        sent_type, payload = conn.sent[0]
        assert sent_type == ServerToDevice.SKILL_EXECUTE
        assert payload["skill"] == "nod"
        assert payload["arguments"] == {}
        request_id = payload["request_id"]
        assert request_id

        # The bridge's skill.result travels through the normal device router.
        raw = json.dumps(make_message(
            DeviceToServer.SKILL_RESULT,
            {"request_id": request_id, "skill": "nod", "ok": True,
             "message": "机器鸭点了点头。"},
        ))
        await manager._handle_message(conn, raw)
        result = await task
        assert result["ok"] is True
        assert result["skill"] == "nod"
        assert manager._skill_waiters == {}

    asyncio.run(run())


def test_send_safe_skill_timeout_cleans_waiter():
    async def run():
        manager = DeviceManager(Settings(device_token="t"), FakeUI())
        conn = FakeDeviceConnection()
        manager._conn = conn
        with pytest.raises(asyncio.TimeoutError):
            await manager.send_safe_skill("nod", {}, timeout_s=0.01)
        assert manager._skill_waiters == {}

    asyncio.run(run())


def test_device_disconnect_fails_pending_skill_waiters():
    async def run():
        manager = DeviceManager(Settings(device_token="t"), FakeUI())
        conn = FakeDeviceConnection()
        manager._conn = conn
        task = asyncio.create_task(manager.send_safe_skill("nod", {}, timeout_s=2.0))
        await _wait_for_sent(conn)
        manager._fail_skill_waiters_for(conn)
        with pytest.raises(DeviceOffline):
            await task
        assert manager._skill_waiters == {}

    asyncio.run(run())


def test_skill_result_for_wrong_connection_is_ignored():
    async def run():
        manager = DeviceManager(Settings(device_token="t"), FakeUI())
        conn = FakeDeviceConnection()
        other = FakeDeviceConnection()
        manager._conn = conn
        task = asyncio.create_task(manager.send_safe_skill("nod", {}, timeout_s=2.0))
        await _wait_for_sent(conn)
        request_id = conn.sent[0][1]["request_id"]
        manager._resolve_skill_result(
            other, {"request_id": request_id, "ok": True, "skill": "nod"}
        )
        assert not task.done()
        manager._resolve_skill_result(
            conn, {"request_id": request_id, "ok": True, "skill": "nod"}
        )
        result = await task
        assert result["ok"] is True

    asyncio.run(run())
