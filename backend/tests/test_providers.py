import asyncio
import base64
import importlib.metadata
import math
import struct
import threading
import wave

import pytest

from app.config import Settings
from app.models.events import ProviderEventType
from app.providers.base import ProviderUnavailable
from app.providers.manager import ProviderManager
from app.providers.mock_provider import MockProvider
from app.providers.qwen_realtime import (
    INPUT_RATE,
    OUTPUT_RATE,
    QwenRealtimeProvider,
    build_ws_url,
)


def test_mock_provider_pipeline_no_asr_and_labelled():
    async def run():
        provider = MockProvider(simulated_latency_s=0)
        await provider.connect()
        await provider.start_session("sess")
        await provider.send_audio(bytes(960), 0)
        await provider.send_audio(bytes(960), 1)
        await provider.finish_input()
        events = []
        async for ev in provider.receive_events():
            events.append(ev)
            if ev.type == ProviderEventType.RESPONSE_COMPLETED:
                break
        await provider.close()
        return events

    events = asyncio.run(run())
    types = [e.type for e in events]
    assert ProviderEventType.TRANSCRIPT_PARTIAL not in types
    assert ProviderEventType.TRANSCRIPT_FINAL not in types
    assert ProviderEventType.RESPONSE_TEXT_DELTA in types
    assert ProviderEventType.RESPONSE_AUDIO_CHUNK in types
    assert types[-1] == ProviderEventType.RESPONSE_COMPLETED
    completed = events[-1]
    assert completed.simulated is True
    assert "未进行真实语音识别" in completed.text
    assert "0.04" in completed.text
    audio = [e.audio for e in events if e.type == ProviderEventType.RESPONSE_AUDIO_CHUNK]
    assert audio and all(len(c) == 960 for c in audio[:-1])
    assert completed.metadata["input_bytes"] == 1920
    assert completed.metadata["input_frames"] == 2
    # 20 ms chunks of 24 kHz S16_LE = 960 bytes
    assert all(e.simulated for e in events)


def test_mock_audio_asset_format():
    p = Settings().mock_audio_path
    with wave.open(str(p), "rb") as w:
        assert w.getframerate() == 24000
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2
        assert w.getnframes() > 0


def test_qwen_blocked_without_credentials():
    s = Settings()
    p = QwenRealtimeProvider(s)
    st = p.status()
    assert st["available"] is False
    assert "DASHSCOPE_API_KEY" in st["reason"]
    assert "QWEN_WORKSPACE_ID" in st["reason"]
    assert "QWEN_MODEL" in st["reason"]
    with pytest.raises(ProviderUnavailable):
        asyncio.run(p.connect())
    with pytest.raises(ProviderUnavailable):
        asyncio.run(p.start_session("s"))
    mgr = ProviderManager(s)
    with pytest.raises(ProviderUnavailable):
        mgr.create("qwen")


def test_qwen_status_with_fake_config_does_not_call_network():
    s = Settings(qwen_api_key="fake-key-not-real", qwen_workspace_id="ws-test",
                 qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing")
    p = QwenRealtimeProvider(s)
    st = p.status()
    assert st["available"] is True
    details = st["details"]
    assert details["workspace_configured"] is True
    assert details["api_key_configured"] is True
    assert details["protocol"] == "qwen_audio_realtime"
    assert details["real_session_tested"] is False
    assert details["endpoint_template"] == (
        "wss://<workspace>.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime"
        "?model=qwen-audio-3.1-realtime-flash"
    )
    assert details["input"]["sample_rate"] == INPUT_RATE == 16000
    assert details["input"]["format"] == "pcm"
    assert details["input"]["channels"] == 1
    assert details["input"]["bit_depth"] == 16
    assert details["output"]["sample_rate"] == OUTPUT_RATE == 24000
    assert details["output"]["format"] == "pcm"
    # never expose the key, workspace, or a full workspace-scoped URL
    rendered = str(st)
    assert "fake-key-not-real" not in rendered
    assert "ws-test" not in rendered


def test_qwen_rejects_old_models_and_us_region():
    s = Settings(qwen_api_key="fake", qwen_workspace_id="ws",
                 qwen_model="qwen3.8-omni-flash-realtime", qwen_region="us-east-1")
    st = QwenRealtimeProvider(s).status()
    assert st["available"] is False
    assert "qwen-audio-3.1-realtime-flash" in st["reason"]
    assert "us-east-1" in st["reason"]
    assert st["details"]["endpoint_template"] is None

    s2 = Settings(qwen_api_key="fake", qwen_workspace_id="ws",
                  qwen_model="qwen-audio-3.1-realtime-plus", qwen_region="ap-southeast-1")
    st2 = QwenRealtimeProvider(s2).status()
    assert st2["available"] is True
    assert st2["details"]["endpoint_template"] == (
        "wss://<workspace>.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime"
        "?model=qwen-audio-3.1-realtime-plus"
    )


def test_build_ws_url_regions():
    assert build_ws_url("cn-beijing", "abc") == (
        "wss://abc.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime"
    )
    assert build_ws_url("ap-southeast-1", "abc") == (
        "wss://abc.ap-southeast-1.maas.aliyuncs.com/api-ws/v1/realtime"
    )
    with pytest.raises(ValueError):
        build_ws_url("us-east-1", "abc")
    with pytest.raises(ValueError):
        build_ws_url("cn-beijing", "")


def test_qwen_requires_recent_sdk(monkeypatch):
    monkeypatch.setattr("app.providers.qwen_realtime.qwen_sdk_version", lambda: "2.0.1")
    s = Settings(qwen_api_key="fake", qwen_workspace_id="ws",
                 qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing")
    st = QwenRealtimeProvider(s).status()
    assert st["available"] is False
    assert "2.1.6" in st["reason"]


def test_qwen_event_mapping():
    s = Settings(qwen_api_key="fake", qwen_workspace_id="ws",
                 qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing")
    p = QwenRealtimeProvider(s)
    p._session_id = "s"
    audio_payload = b"\x01\x02\x03\x04" * 240  # exactly 960 bytes = 20 ms at 24 kHz
    audio = base64.b64encode(audio_payload).decode()
    events = []
    events += p._map_event({"type": "conversation.item.input_audio_transcription.delta", "text": "你"})
    events += p._map_event({"type": "conversation.item.input_audio_transcription.completed", "transcript": "你好"})
    events += p._map_event({"type": "response.created"})
    events += p._map_event({"type": "response.audio_transcript.delta", "delta": "你"})
    events += p._map_event({"type": "response.text.delta", "delta": "duplicate-should-be-ignored"})
    events += p._map_event({"type": "response.audio_transcript.delta", "delta": "好"})
    events += p._map_event({"type": "response.audio.delta", "delta": audio})
    events += p._map_event({"type": "response.done", "response": {"id": "r1", "status": "completed"}})
    events += p._map_event({"type": "error", "error": {"message": "boom", "code": "bad"}})
    types = [e.type for e in events]
    assert types == [
        ProviderEventType.TRANSCRIPT_PARTIAL,
        ProviderEventType.TRANSCRIPT_FINAL,
        ProviderEventType.RESPONSE_TEXT_DELTA,
        ProviderEventType.RESPONSE_TEXT_DELTA,
        ProviderEventType.RESPONSE_AUDIO_CHUNK,
        ProviderEventType.RESPONSE_COMPLETED,
        ProviderEventType.PROVIDER_ERROR,
    ]
    assert events[0].text == "你" and events[1].text == "你好"
    assert events[2].text == "你" and events[3].text == "好"  # text.delta duplicate ignored
    assert events[4].audio == audio_payload
    assert events[4].metadata["sample_rate"] == 24000
    assert events[5].metadata["response_id"] == "r1"
    assert events[5].metadata["input_sample_rate"] == 16000
    assert events[5].metadata["output_sample_rate"] == 24000
    assert "boom" in events[6].text
    assert all(not e.simulated for e in events)


def test_qwen_failed_and_cancelled_response_become_provider_error():
    s = Settings(qwen_api_key="fake", qwen_workspace_id="ws",
                 qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing")
    p = QwenRealtimeProvider(s)
    p._session_id = "s"
    for status, reason in (("failed", "tts_error"), ("cancelled", "client_cancelled")):
        events = p._map_event({
            "type": "response.done",
            "response": {"id": "r2", "status": status, "status_details": {"reason": reason}},
        })
        assert len(events) == 1
        assert events[0].type == ProviderEventType.PROVIDER_ERROR
        assert status in events[0].text


def test_qwen_receiver_exception_keeps_safe_error_detail():
    secret_key = "sk-test-secret"
    secret_workspace = "ws-test-secret"
    s = Settings(qwen_api_key=secret_key, qwen_workspace_id=secret_workspace,
                 qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing")
    p = QwenRealtimeProvider(s)
    p._session_id = "s"

    class FakeDashScopeError(Exception):
        code = "Throttling.RateQuota"
        status_code = 429
        message = f"quota exceeded for {secret_key} in {secret_workspace}"

    class FailingEvents:
        def events(self):
            raise FakeDashScopeError()

    p._receiver_loop(FailingEvents())
    assert "code=Throttling.RateQuota" in p._handshake_error
    assert "status=429" in p._handshake_error
    assert secret_key not in p._handshake_error
    assert secret_workspace not in p._handshake_error
    assert "<redacted>" in p._handshake_error


def test_qwen_audio_is_rechunked_to_960_bytes_and_tail_flushed_before_completion():
    s = Settings(qwen_api_key="fake", qwen_workspace_id="ws",
                 qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing")
    p = QwenRealtimeProvider(s)
    p._session_id = "s"
    p._map_event({"type": "response.created"})
    payload = bytes(range(256)) * 9 + bytes(96)  # 2400 bytes, > two 960-byte frames
    events = p._map_event({
        "type": "response.audio.delta",
        "delta": base64.b64encode(payload).decode(),
        "response_id": "r1",
    })
    # 2400 = 2 * 960 + 480; the 480-byte tail is held until response.done
    assert [len(e.audio) for e in events] == [960, 960]
    assert all(e.type == ProviderEventType.RESPONSE_AUDIO_CHUNK for e in events)
    done_events = p._map_event({
        "type": "response.done", "response": {"id": "r1", "status": "completed"},
    })
    assert [e.type for e in done_events] == [
        ProviderEventType.RESPONSE_AUDIO_CHUNK,
        ProviderEventType.RESPONSE_COMPLETED,
    ]
    assert len(done_events[0].audio) == 480
    assert sum(len(e.audio) for e in events + done_events[:1]) == len(payload)
    assert not p._output_pending


class FakeQwenSession:
    def __init__(self):
        self.appended: list[bytes] = []
        self.commit_calls = 0
        self.response_calls = 0
        self.clear_calls = 0

    def append_audio(self, pcm: bytes) -> None:
        self.appended.append(pcm)

    def commit(self) -> None:
        self.commit_calls += 1

    def create_response(self) -> None:
        self.response_calls += 1

    def clear_appended_audio(self) -> None:
        self.clear_calls += 1


def test_qwen_resamples_24k_to_16k_and_uses_ptt():
    async def run():
        s = Settings(qwen_api_key="fake", qwen_workspace_id="ws",
                     qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing")
        p = QwenRealtimeProvider(s)
        fake = FakeQwenSession()
        p._session = fake
        p._session_id = "s"
        frame = struct.pack("<480h", *([1000] * 480))
        await p.send_audio(frame, 0)
        await p.send_audio(frame, 1)
        assert [len(x) for x in fake.appended] == [640, 640]
        # an aborted turn leaves the input dirty; a new seq=0 clears it
        await p.send_audio(frame, 0)
        assert fake.clear_calls == 1
        await p.finish_input()
        assert fake.commit_calls == 1 and fake.response_calls == 1
        # after finish the input is clean; the next turn's seq=0 need not clear
        await p.send_audio(frame, 0)
        assert fake.clear_calls == 1
        assert len(fake.appended) == 4
        return p

    async def options_test():
        s = Settings(qwen_api_key="fake", qwen_workspace_id="ws",
                     qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing",
                     qwen_voice="longanqian_v3.1", qwen_instructions="be brief")
        opts = QwenRealtimeProvider(s)._session_update_options()
        assert opts["output_modalities"] == ["text", "audio"]
        assert opts["enable_turn_detection"] is False
        assert opts["input_audio_format"] == "pcm"
        assert opts["output_audio_format"] == "pcm"
        assert opts["voice"] == "longanqian_v3.1"
        assert opts["instructions"] == "be brief"

    asyncio.run(run())
    asyncio.run(options_test())


class FakeSDKSession:
    """Minimal fake of dashscope's RealtimeSession for the handshake path."""

    def __init__(self):
        self._updated_after_send = threading.Event()
        self._closed_event = threading.Event()
        self.update_kwargs = None
        self.connected = False
        self.closed = False

    def connect(self) -> None:
        self.connected = True

    def events(self):
        yield {"type": "session.created", "session": {"id": "rt-test"}}
        if not self._updated_after_send.wait(5.0):
            return
        yield {"type": "session.updated", "session": {"id": "rt-test"}}
        self._closed_event.wait(5.0)

    def update_session(self, **kwargs) -> None:
        self.update_kwargs = kwargs
        self._updated_after_send.set()

    def close(self) -> None:
        self.closed = True
        self._closed_event.set()


def test_qwen_start_session_waits_for_created_and_updated():
    async def run():
        class FakeRealtime:
            def __init__(self, session):
                self.session = session
                self.kwargs = None

            def connect(self, **kwargs):
                self.kwargs = kwargs
                return self.session

        class FakeClient:
            def __init__(self, session):
                self.audio = type("Audio", (), {})()
                self.audio.realtime = FakeRealtime(session)

        s = Settings(qwen_api_key="fake", qwen_workspace_id="ws-test",
                     qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing")
        fake = FakeSDKSession()
        p = QwenRealtimeProvider(s)
        p._connected = True
        p._client = FakeClient(fake)
        await p.start_session("sess")
        assert fake.connected is True
        assert fake.update_kwargs is not None
        assert fake.update_kwargs["enable_turn_detection"] is False
        assert fake.update_kwargs["input_audio_format"] == "pcm"
        assert fake.update_kwargs["output_audio_format"] == "pcm"
        assert p._handshake_done is True
        await p.close()
        assert fake.closed is True

    asyncio.run(run())


def test_qwen_sdk_qwen_audio_wire_contract():
    """Offline SDK check: dashscope 2.1.6 builds the Qwen-Audio PTT session.update."""
    dashscope = pytest.importorskip("dashscope")
    if importlib.metadata.version("dashscope") < "2.1.6":
        pytest.skip("dashscope >= 2.1.6 required for the qwen_audio protocol")
    client = dashscope.Client(api_key="fake-key", workspace="ws-test", region="cn-beijing")
    session = client.audio.realtime.connect(
        model="qwen-audio-3.1-realtime-flash", workspace="ws-test"
    )
    assert session._protocol == "qwen_audio"
    assert session.url == (
        "wss://ws-test.cn-beijing.maas.aliyuncs.com/api-ws/v1/realtime"
        "?model=qwen-audio-3.1-realtime-flash"
    )
    captured = {}
    session.send_event = lambda event: captured.update(event)  # type: ignore[method-assign]
    settings = Settings(qwen_api_key="fake", qwen_workspace_id="ws-test",
                        qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing")
    session.update_session(**QwenRealtimeProvider(settings)._session_update_options())
    assert captured["type"] == "session.update"
    wire = captured["session"]
    assert wire["modalities"] == ["text", "audio"]
    assert wire["input_audio_format"] == "pcm"
    assert wire["output_audio_format"] == "pcm"
    assert wire["turn_detection"] is None
    assert wire["input_audio_transcription"] == {}


def test_qwen_exposes_only_safe_robot_tools():
    settings = Settings(
        qwen_api_key="fake", qwen_workspace_id="ws",
        qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing",
    )
    options = QwenRealtimeProvider(settings)._session_update_options()
    names = {tool["function"]["name"] for tool in options["tools"]}
    assert names == {"quack", "nod", "shake_head", "look_forward", "look_at_person"}
    for forbidden in ("walk", "stand", "sit", "roulade", "kick_left", "robot.do"):
        assert forbidden not in names
    assert all(tool["type"] == "function" for tool in options["tools"])


def test_qwen_function_call_events_emit_tool_calls_after_done():
    settings = Settings(
        qwen_api_key="fake", qwen_workspace_id="ws",
        qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing",
    )
    p = QwenRealtimeProvider(settings)
    p._session_id = "s"
    events = []
    events += p._map_event({"type": "response.created"})
    events += p._map_event({
        "type": "response.output_item.added",
        "item": {"id": "item_1", "type": "function_call", "call_id": "call_1",
                 "name": "nod", "arguments": ""},
    })
    events += p._map_event({
        "type": "response.function_call_arguments.delta",
        "item_id": "item_1", "call_id": "call_1", "delta": "{}",
    })
    events += p._map_event({
        "type": "response.function_call_arguments.done",
        "item_id": "item_1", "call_id": "call_1", "name": "nod", "arguments": "{}",
    })
    events += p._map_event({
        "type": "response.output_item.done",
        "item": {"id": "item_1", "type": "function_call", "call_id": "call_1",
                 "name": "nod", "arguments": "{}"},
    })
    events += p._map_event({
        "type": "response.done",
        "response": {"id": "r1", "status": "completed", "output": [
            {"id": "item_1", "type": "function_call", "call_id": "call_1",
             "name": "nod", "arguments": "{}"}
        ]},
    })
    types = [e.type for e in events]
    assert types == [ProviderEventType.TOOL_CALLS]
    assert events[0].metadata["response_id"] == "r1"
    assert events[0].metadata["tool_calls"] == [
        {"call_id": "call_1", "name": "nod", "arguments": "{}"}
    ]


def test_qwen_tool_call_with_preamble_audio_keeps_tail_before_tool_event():
    settings = Settings(
        qwen_api_key="fake", qwen_workspace_id="ws",
        qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing",
    )
    p = QwenRealtimeProvider(settings)
    p._session_id = "s"
    events = []
    events += p._map_event({"type": "response.created"})
    events += p._map_event({
        "type": "response.audio.delta",
        "delta": base64.b64encode(b"\x00" * 1440).decode(),
        "response_id": "r1",
    })
    events += p._map_event({
        "type": "response.function_call_arguments.done",
        "item_id": "item_1", "call_id": "call_1", "name": "quack", "arguments": "{}",
    })
    events += p._map_event({
        "type": "response.done",
        "response": {"id": "r1", "status": "completed", "output": [
            {"id": "item_1", "type": "function_call", "call_id": "call_1",
             "name": "quack", "arguments": "{}"}
        ]},
    })
    assert [e.type for e in events] == [
        ProviderEventType.RESPONSE_AUDIO_CHUNK,
        ProviderEventType.RESPONSE_AUDIO_CHUNK,
        ProviderEventType.TOOL_CALLS,
    ]
    assert sum(len(e.audio) for e in events if e.audio is not None) == 1440
    assert ProviderEventType.RESPONSE_COMPLETED not in [e.type for e in events]


class FakeToolSession:
    def __init__(self):
        self.items = []
        self.responses = 0

    def create_item(self, item):
        self.items.append(item)

    def create_response(self):
        self.responses += 1


def test_qwen_sends_function_call_outputs_then_continue_response():
    async def run():
        settings = Settings(
            qwen_api_key="fake", qwen_workspace_id="ws",
            qwen_model="qwen-audio-3.1-realtime-flash", qwen_region="cn-beijing",
        )
        p = QwenRealtimeProvider(settings)
        fake = FakeToolSession()
        p._session = fake
        await p.send_tool_results([
            {"call_id": "call_1", "output": '{"ok": true, "skill": "nod"}'},
            {"call_id": "call_2", "output": '{"ok": false}'},
        ])
        assert fake.items == [
            {"type": "function_call_output", "call_id": "call_1",
             "output": '{"ok": true, "skill": "nod"}'},
            {"type": "function_call_output", "call_id": "call_2",
             "output": '{"ok": false}'},
        ]
        assert fake.responses == 1

    asyncio.run(run())
