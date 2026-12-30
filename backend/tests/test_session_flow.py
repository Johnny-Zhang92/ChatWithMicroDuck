import asyncio
import struct

from app.config import Settings
from app.core.audio_router import AudioRouter, CHUNK_BYTES
from app.core.session_manager import SessionManager
from app.models.events import ProviderEvent, ProviderEventType, ServerToUi
from app.models.session import SessionState
from app.providers.base import BaseProvider
from app.providers.manager import ProviderManager


class FakeDevice:
    def __init__(self):
        self.online = True
        self.commands = []
        self.binary = []

    async def send_capture_start(self, stream_id, discard_ms=300):
        self.commands.append(("capture.start", stream_id, discard_ms))

    async def send_capture_stop(self, stream_id, reason="user_stop"):
        self.commands.append(("capture.stop", stream_id, reason))

    async def send_playback_start(self, stream_id):
        self.commands.append(("playback.start", stream_id))

    async def send_playback_end(self, stream_id, reason="finished"):
        self.commands.append(("playback.stop", stream_id, reason))

    async def send_binary(self, data):
        self.binary.append(data)

    def has(self, name):
        return any(c[0] == name for c in self.commands)

    def last(self, name):
        for c in reversed(self.commands):
            if c[0] == name:
                return c
        return None


class FakeUI:
    def __init__(self):
        self.messages = []

    async def broadcast_event(self, type_, payload=None):
        self.messages.append((type_, payload or {}))

    def types(self):
        return [m[0] for m in self.messages]


async def wait_for(predicate, timeout=5.0, interval=0.01):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            raise AssertionError("timed out waiting for condition")
        await asyncio.sleep(interval)


async def scenario():
    settings = Settings(provider="mock", debug_record_audio=False)
    device = FakeDevice()
    ui = FakeUI()
    router = AudioRouter(settings)
    manager = SessionManager(settings, device, router, ui, ProviderManager(settings))

    snap = await manager.ptt_start()
    assert snap["active"] is True
    assert snap["state"] == "PREPARING"
    await wait_for(lambda: device.has("capture.start"))
    _, stream_id, discard = device.last("capture.start")
    assert discard == 300
    assert manager.snapshot()["state"] == "PREPARING"

    await manager.handle_capture_ready({"stream_id": stream_id})
    assert manager.snapshot()["state"] == "RECORDING"

    for seq in range(10):
        payload = bytes([seq & 0xFF, 0]) * (CHUNK_BYTES // 2)
        await manager.handle_device_binary("dev", struct.pack(">I", seq) + payload)

    await manager.ptt_stop()
    await wait_for(lambda: device.has("capture.stop"))
    assert manager.snapshot()["state"] == "RECORDING"
    await manager.handle_capture_stopped({
        "stream_id": stream_id, "reason": "stopped", "frames_sent": 10,
        "bytes_sent": 10 * CHUNK_BYTES, "sequence_number": 9,
    })
    await wait_for(lambda: device.has("playback.start"))
    _, playback_id = device.last("playback.start")
    assert manager.snapshot()["state"] == "PLAYING"
    await manager.handle_playback_started({"stream_id": playback_id})
    await wait_for(lambda: device.has("playback.stop"))
    # all mock audio frames were sent in order with 4-byte big-endian sequence
    frames = device.binary
    assert len(frames) > 10
    for i, frame in enumerate(frames):
        assert struct.unpack(">I", frame[:4])[0] == i
        payload_len = len(frame) - 4
        assert 0 < payload_len <= 960
        if i < len(frames) - 1:
            assert payload_len == 960
    await manager.handle_playback_finished({
        "stream_id": playback_id, "reason": "finished",
        "frames_received": len(frames), "bytes_received": sum(len(f) - 4 for f in frames),
        "sequence_number": len(frames) - 1,
    })
    await wait_for(lambda: manager.snapshot()["state"] == "IDLE")
    snap = manager.snapshot()
    assert snap["turns_completed"] == 1
    roles = [e["role"] for e in snap["conversation"]]
    assert roles == ["system", "assistant"]
    assert snap["conversation"][0]["simulated"] is True
    assert "未进行真实语音识别" in snap["conversation"][1]["text"]
    assert snap["conversation"][1]["simulated"] is True
    assert snap["conversation"][1]["provider"] == "mock"
    m = snap["last_turn"]
    assert m["capture_seconds"] == 0.2
    assert m["playback_frames"] == len(frames)
    assert m["playback_seconds"] == round(sum(len(f) - 4 for f in frames) / 48000.0, 3)
    assert m["timing"]["first_text_ms"] is not None
    assert m["timing"]["first_audio_ms"] is not None
    # no transcript.* events for MockProvider
    assert "transcript.final" not in ui.types()
    assert "response.completed" in ui.types()
    assert "audio.capture.ready" in ui.types()

    final = await manager.stop_session("test_end")
    assert final["active"] is False
    return ui


def test_mock_ptt_flow():
    ui = asyncio.run(scenario())
    assert "session.stopped" in ui.types()


def test_qwen_provider_blocked_in_session():
    async def run():
        settings = Settings(provider="qwen", qwen_api_key="", qwen_workspace_id="", qwen_model="")
        manager = SessionManager(settings, FakeDevice(), AudioRouter(settings), FakeUI(), ProviderManager(settings))
        try:
            await manager.start_session("qwen")
            raise AssertionError("should have raised")
        except Exception as exc:
            assert "BLOCKED" in str(exc) or "DASHSCOPE_API_KEY" in str(exc)

    asyncio.run(run())


class EndingProvider(BaseProvider):
    name = "fake-qwen"

    async def connect(self):
        pass

    async def start_session(self, session_id):
        self._session_id = session_id

    async def send_audio(self, pcm, sequence_number):
        pass

    async def finish_input(self):
        pass

    async def close(self):
        self._closed = True

    def status(self):
        return {"name": "fake-qwen", "available": True}

    def push_error(self, text):
        self._events.put_nowait(ProviderEvent(
            type=ProviderEventType.PROVIDER_ERROR,
            session_id=self._session_id,
            text=text,
        ))

    def end(self):
        self._events.put_nowait(None)


class StubProviderManager:
    def __init__(self, provider):
        self.provider = provider

    def default_name(self):
        return "qwen"

    def create(self, name=None):
        return self.provider


def test_provider_error_while_idle_stops_session_with_detail():
    async def run():
        settings = Settings(provider="qwen")
        ui = FakeUI()
        provider = EndingProvider()
        manager = SessionManager(
            settings, FakeDevice(), AudioRouter(settings), ui,
            StubProviderManager(provider),
        )
        await manager.start_session("qwen")
        assert manager.snapshot()["active"] is True
        provider.push_error(
            "Qwen Realtime connection error: DashScopeError | code=Throttling.RateQuota"
        )
        provider.end()
        await wait_for(lambda: manager.session is None)
        assert manager.snapshot()["active"] is False
        errors = [payload for typ, payload in ui.messages if typ == ServerToUi.ERROR]
        assert errors and "Throttling.RateQuota" in errors[-1]["message"]
        stopped = [payload for typ, payload in ui.messages if typ == "session.stopped"]
        assert stopped and stopped[-1]["reason"] == "provider_error"

    asyncio.run(run())


def test_silent_provider_end_while_idle_stops_zombie_session():
    async def run():
        settings = Settings(provider="qwen")
        ui = FakeUI()
        provider = EndingProvider()
        manager = SessionManager(
            settings, FakeDevice(), AudioRouter(settings), ui,
            StubProviderManager(provider),
        )
        await manager.start_session("qwen")
        provider.end()
        await wait_for(lambda: manager.session is None)
        assert manager.snapshot()["active"] is False
        errors = [payload for typ, payload in ui.messages if typ == ServerToUi.ERROR]
        assert errors and "会话已断开" in errors[-1]["message"]
        stopped = [payload for typ, payload in ui.messages if typ == "session.stopped"]
        assert stopped and stopped[-1]["reason"] == "provider_error"

    asyncio.run(run())
