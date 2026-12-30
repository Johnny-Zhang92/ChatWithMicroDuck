"""Session Manager: conversation lifecycle, PTT turns, provider and audio routing."""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.config import Settings
from app.core.audio_router import (
    BYTES_PER_SECOND,
    AudioFrameError,
    AudioRouter,
)
from app.core.device_manager import DeviceManager, DeviceOffline
from app.core.event_manager import UIBus
from app.core.robot_skills import (
    MAX_TOOL_CALLS_PER_RESPONSE,
    MAX_TOOL_ROUNDS_PER_TURN,
    RobotSkillExecutor,
)
from app.models.events import (
    ProviderEvent,
    ProviderEventType,
    ServerToUi,
)
from app.models.session import (
    ConversationEntry,
    ProviderStatus,
    SessionSnapshot,
    SessionState,
)
from app.providers.base import BaseProvider, ProviderUnavailable
from app.providers.manager import ProviderManager

log = logging.getLogger(__name__)


class SessionConflict(RuntimeError):
    pass


class SessionError(RuntimeError):
    pass


class TurnFailed(RuntimeError):
    pass


def _iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time(), tz=timezone.utc).isoformat()


@dataclass
class Turn:
    stream_id: str
    playback_stream_id: str
    created_at: float = field(default_factory=time.time)
    capture_ready_at: float | None = None
    capture_started_at: float | None = None
    capture_stopped_at: float | None = None
    first_text_at: float | None = None
    first_audio_at: float | None = None
    frames_received: int = 0
    bytes_received: int = 0
    audio_seconds: float = 0.0
    text_parts: list[str] = field(default_factory=list)
    final_text: str = ""
    simulated: bool = False
    notice_sent: bool = False
    provider_completed: bool = False
    provider_metadata: dict[str, Any] = field(default_factory=dict)
    tool_rounds: int = 0
    playback_task: asyncio.Task | None = None
    audio_queue: asyncio.Queue | None = None
    playback_started_future: asyncio.Future | None = None
    playback_finished_future: asyncio.Future | None = None
    playback_frames_sent: int = 0
    playback_bytes_sent: int = 0
    playback_stop_reason: str | None = None
    playback_error: str | None = None
    cancelled: bool = False
    error: str | None = None
    capture_quality: dict[str, Any] = field(default_factory=dict)


@dataclass
class LiveSession:
    session_id: str
    provider: BaseProvider
    provider_name: str
    simulated: bool
    created_at: float = field(default_factory=time.time)
    state: SessionState = SessionState.IDLE
    turn: Turn | None = None
    entries: list[ConversationEntry] = field(default_factory=list)
    turns_completed: int = 0
    last_metrics: dict[str, Any] | None = None
    error: str | None = None
    provider_task: asyncio.Task | None = None
    stopping: bool = False


class SessionManager:
    def __init__(
        self,
        settings: Settings,
        device_manager: DeviceManager,
        audio_router: AudioRouter,
        ui_bus: UIBus,
        provider_manager: ProviderManager,
    ) -> None:
        self._settings = settings
        self._device = device_manager
        self._router = audio_router
        self._ui = ui_bus
        self._providers = provider_manager
        self._session: LiveSession | None = None
        self._op_lock = asyncio.Lock()
        self._skills = RobotSkillExecutor(device_manager, settings)

    # ================= public state =================
    @property
    def session(self) -> LiveSession | None:
        return self._session

    def snapshot(self) -> dict[str, Any]:
        s = self._session
        if s is None:
            return SessionSnapshot(active=False).model_dump(mode="json")
        return SessionSnapshot(
            active=True,
            session_id=s.session_id,
            state=s.state,
            provider=s.provider_name,
            simulated=s.simulated,
            stream_id=s.turn.stream_id if s.turn else None,
            error=s.error,
            created_at=_iso(s.created_at),
            conversation=list(s.entries),
            last_turn=s.last_metrics,
            turns_completed=s.turns_completed,
        ).model_dump(mode="json")

    def _state_payload(self, s: LiveSession | None = None, active: bool | None = None) -> dict[str, Any]:
        s = s or self._session
        if s is None:
            return {
                "active": False, "session_id": None, "state": SessionState.IDLE.value,
                "provider": None, "simulated": None, "stream_id": None,
                "error": None, "turns_completed": 0, "last_turn": None,
            }
        return {
            "active": True if active is None else active,
            "session_id": s.session_id,
            "state": s.state.value,
            "provider": s.provider_name,
            "simulated": s.simulated,
            "stream_id": s.turn.stream_id if s.turn else None,
            "error": s.error,
            "turns_completed": s.turns_completed,
            "last_turn": s.last_metrics,
        }

    async def _broadcast_state(self, s: LiveSession | None = None, active: bool | None = None) -> None:
        try:
            await self._ui.broadcast_event(ServerToUi.SESSION_STATE, self._state_payload(s, active))
        except Exception:
            log.debug("session state broadcast failed", exc_info=True)

    async def _emit_ui(self, type_: str, payload: dict[str, Any] | None = None) -> None:
        try:
            await self._ui.broadcast_event(type_, payload or {})
        except Exception:
            log.debug("ui broadcast failed", exc_info=True)

    async def _emit_error(self, message: str, code: str = "error", **extra: Any) -> None:
        await self._emit_ui(ServerToUi.ERROR, {"code": code, "message": message, **extra})

    def _add_entry(
        self, s: LiveSession, role: str, text: str, *, provider: str | None = None,
        simulated: bool = False, metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry = ConversationEntry(
            id=uuid.uuid4().hex[:12],
            role=role,
            text=text,
            timestamp=_iso(),
            provider=provider,
            simulated=simulated,
            metadata=metadata or {},
        )
        s.entries.append(entry)
        if len(s.entries) > 200:
            del s.entries[: len(s.entries) - 200]
        return entry.model_dump(mode="json")

    # ================= session lifecycle =================
    async def start_session(self, provider_name: str | None = None) -> dict[str, Any]:
        async with self._op_lock:
            return await self._start_session_locked(provider_name)

    async def _start_session_locked(self, provider_name: str | None = None) -> dict[str, Any]:
        if self._session is not None:
            raise SessionConflict("当前已有活动会话，请先结束")
        if not self._device.online:
            raise DeviceOffline("Microduck 离线，无法创建会话")
        name = (provider_name or self._providers.default_name()).lower()
        if name not in ("mock", "qwen"):
            raise SessionError(f"未知 Provider: {name}")
        try:
            provider = self._providers.create(name)
        except ProviderUnavailable as exc:
            raise SessionError(str(exc)) from exc
        session_id = uuid.uuid4().hex
        try:
            await provider.connect()
            await provider.start_session(session_id)
        except ProviderUnavailable as exc:
            await self._safe_close(provider)
            raise SessionError(str(exc)) from exc
        except Exception as exc:
            await self._safe_close(provider)
            log.exception("provider session start failed")
            raise SessionError(f"Provider 初始化失败: {type(exc).__name__}: {exc}") from exc
        if not self._device.online:
            await self._safe_close(provider)
            raise DeviceOffline("Microduck 在会话创建期间离线")
        s = LiveSession(
            session_id=session_id,
            provider=provider,
            provider_name=name,
            simulated=bool(getattr(provider, "simulated", name == "mock")),
        )
        self._session = s
        s.provider_task = asyncio.create_task(self._consume_provider(s), name=f"provider-{name}-{session_id[:8]}")
        log.info("session started: %s provider=%s", session_id, name)
        await self._emit_ui(ServerToUi.SESSION_STARTED, self._state_payload(s))
        await self._broadcast_state(s)
        return self.snapshot()

    @staticmethod
    async def _safe_close(provider: BaseProvider) -> None:
        try:
            await provider.close()
        except Exception:
            log.debug("provider close failed", exc_info=True)

    async def stop_session(self, reason: str = "user_stop") -> dict[str, Any]:
        async with self._op_lock:
            s = self._session
            if s is None:
                return self.snapshot()
            s.stopping = True
            s.error = None
            t = s.turn
            if t is not None:
                await self._send_stop_best_effort(s, t)
                await self._cleanup_turn(s, t)
            s.state = SessionState.IDLE
            self._session = None
            if s.provider_task is not None and not s.provider_task.done():
                s.provider_task.cancel()
                try:
                    await s.provider_task
                except (asyncio.CancelledError, Exception):
                    pass
            await self._safe_close(s.provider)
            log.info("session stopped: %s reason=%s", s.session_id, reason)
            stopped_payload = self._state_payload(s, active=False)
            stopped_payload["reason"] = reason
            await self._emit_ui(ServerToUi.SESSION_STOPPED, stopped_payload)
            await self._broadcast_state(None)
            return self.snapshot()

    # ================= PTT turns =================
    async def ptt_start(self, provider_name: str | None = None) -> dict[str, Any]:
        async with self._op_lock:
            if self._session is None:
                await self._start_session_locked(provider_name)
            s = self._session
            assert s is not None
            if s.state is not SessionState.IDLE or s.turn is not None:
                raise SessionConflict(f"当前会话状态为 {s.state.value}，不能开始新的录音")
            if not self._device.online:
                raise DeviceOffline("Microduck 离线，无法开始录音")
            stream_id = "cap-" + uuid.uuid4().hex[:16]
            turn = Turn(stream_id=stream_id, playback_stream_id="pb-" + uuid.uuid4().hex[:16])
            s.turn = turn
            s.state = SessionState.PREPARING
            s.error = None
            self._router.begin_capture(stream_id)
            await self._broadcast_state(s)
            try:
                await self._device.send_capture_start(stream_id, discard_ms=300)
            except Exception as exc:
                self._cleanup_turn_sync(s, turn)
                s.state = SessionState.IDLE
                s.error = "无法向设备发送录音指令"
                await self._emit_error(s.error, code="device_send_failed")
                await self._broadcast_state(s)
                raise DeviceOffline(s.error) from exc
            log.info("capture requested: %s", stream_id)
            return self.snapshot()

    async def ptt_stop(self) -> dict[str, Any]:
        async with self._op_lock:
            s = self._session
            if s is None or s.turn is None:
                return self.snapshot()
            t = s.turn
            if s.state in (SessionState.PREPARING, SessionState.RECORDING):
                try:
                    await self._device.send_capture_stop(t.stream_id, reason="user_stop")
                except Exception:
                    await self._abort_turn(s, "设备离线，录音结束失败", code="device_offline")
            # PROCESSING / PLAYING: the user already released; nothing to send
            return self.snapshot()

    async def _send_stop_best_effort(self, s: LiveSession, t: Turn) -> None:
        if not self._device.online:
            return
        if s.state in (SessionState.PREPARING, SessionState.RECORDING):
            try:
                await self._device.send_capture_stop(t.stream_id, reason="session_stop")
            except Exception:
                pass
        if t.playback_task is not None:
            try:
                await self._device.send_playback_end(t.playback_stream_id, reason="session_stop")
            except Exception:
                pass

    # ================= device callbacks =================
    async def on_device_connected(self, device_id: str) -> None:
        log.info("session manager sees device connected: %s", device_id)

    async def on_device_disconnected(self, device_id: str) -> None:
        s = self._session
        if s is not None and s.turn is not None:
            await self._abort_turn(s, "Microduck 已断开连接", code="device_offline")
        elif s is not None and s.state is not SessionState.IDLE:
            s.state = SessionState.IDLE
            await self._broadcast_state(s)

    async def handle_capture_ready(self, payload: dict[str, Any]) -> None:
        s = self._session
        if s is None or s.turn is None:
            log.warning("capture.ready without active turn")
            return
        t = s.turn
        if payload.get("stream_id") != t.stream_id:
            log.warning("capture.ready stream mismatch: %s", payload.get("stream_id"))
            return
        if s.state is not SessionState.PREPARING:
            log.debug("ignoring duplicate capture.ready in state %s", s.state)
            return
        t.capture_ready_at = time.time()
        s.state = SessionState.RECORDING
        await self._emit_ui("audio.capture.ready", {
            **payload,
            "state": s.state.value,
            "discard_ms": payload.get("discard_ms", 300),
        })
        await self._broadcast_state(s)
        log.info("capture ready: %s", t.stream_id)

    async def handle_capture_started(self, payload: dict[str, Any]) -> None:
        s = self._session
        if s is None or s.turn is None:
            return
        if payload.get("stream_id") == s.turn.stream_id:
            s.turn.capture_started_at = time.time()

    async def handle_device_binary(self, device_id: str, data: bytes) -> None:
        s = self._session
        if s is None or s.turn is None:
            log.warning("binary audio frame without active turn (device %s)", device_id)
            return
        t = s.turn
        if s.state is not SessionState.RECORDING:
            log.warning("binary audio frame in state %s", s.state.value)
            return
        try:
            seq, pcm = self._router.accept_capture_frame(data)
        except AudioFrameError as exc:
            await self._abort_turn(s, f"音频帧校验失败: {exc}", code="audio_frame_error", send_stop=True)
            return
        t.frames_received += 1
        t.bytes_received += len(pcm)
        t.audio_seconds = round(t.bytes_received / BYTES_PER_SECOND, 3)
        try:
            await s.provider.send_audio(pcm, seq)
        except Exception as exc:
            log.warning("provider rejected audio frame: %s", type(exc).__name__)
            await self._abort_turn(s, f"Provider 接收音频失败: {type(exc).__name__}", code="provider_error", send_stop=True)

    async def handle_capture_stopped(self, payload: dict[str, Any]) -> None:
        s = self._session
        if s is None or s.turn is None:
            return
        t = s.turn
        if payload.get("stream_id") != t.stream_id:
            log.warning("capture.stopped stream mismatch")
            return
        if s.state not in (SessionState.PREPARING, SessionState.RECORDING):
            log.debug("ignoring capture.stopped in state %s", s.state)
            return
        t.capture_stopped_at = time.time()
        if isinstance(payload.get("quality"), dict):
            t.capture_quality = dict(payload["quality"])
        t.frames_received = max(t.frames_received, int(payload.get("frames_sent") or 0))
        self._router.end_capture()
        if t.bytes_received == 0 or t.frames_received == 0:
            t.cancelled = True
            s.state = SessionState.IDLE
            s.error = None
            await self._cleanup_turn(s, t)
            await self._emit_ui(ServerToUi.NOTICE, {"message": "未采集到音频，本次录音已取消"})
            await self._broadcast_state(s)
            log.info("capture stopped with no audio: %s", t.stream_id)
            return
        s.state = SessionState.PROCESSING
        await self._broadcast_state(s)
        try:
            await s.provider.finish_input()
        except Exception as exc:
            log.warning("provider finish_input failed: %s", type(exc).__name__)
            await self._abort_turn(s, f"Provider 结束输入失败: {type(exc).__name__}", code="provider_error")
            return
        log.info("capture stopped: %s frames=%d bytes=%d", t.stream_id, t.frames_received, t.bytes_received)

    async def handle_playback_started(self, payload: dict[str, Any]) -> None:
        s = self._session
        if s is None or s.turn is None:
            return
        t = s.turn
        if payload.get("stream_id") != t.playback_stream_id:
            log.debug("playback.started ignored (stream mismatch)")
            return
        fut = t.playback_started_future
        if fut is not None and not fut.done():
            fut.set_result(True)

    async def handle_playback_finished(self, payload: dict[str, Any]) -> None:
        s = self._session
        if s is None or s.turn is None:
            return
        t = s.turn
        if payload.get("stream_id") != t.playback_stream_id:
            log.debug("playback.finished ignored (stream mismatch)")
            return
        t.playback_stop_reason = str(payload.get("reason") or "finished")
        t.playback_frames_sent = int(payload.get("frames_received") or t.playback_frames_sent)
        t.playback_bytes_sent = int(payload.get("bytes_received") or t.playback_bytes_sent)
        fut = t.playback_finished_future
        if fut is not None and not fut.done():
            fut.set_result(payload)

    async def handle_device_error(self, payload: dict[str, Any]) -> None:
        code = str(payload.get("code") or "device_error")
        message = str(payload.get("message") or "device reported an error")
        log.warning("device error: code=%s message=%s", code, message[:200])
        await self._emit_ui(ServerToUi.ERROR, {"code": code, "message": message})
        s = self._session
        if s is not None and s.turn is not None:
            await self._abort_turn(s, f"设备错误: {message}", code=code, emit_error=False)

    # ================= provider events =================
    async def _consume_provider(self, s: LiveSession) -> None:
        try:
            async for ev in s.provider.receive_events():
                if self._session is not s or s.stopping:
                    break
                await self._handle_provider_event(s, ev)
                if ev.type == ProviderEventType.PROVIDER_ERROR:
                    break
        except asyncio.CancelledError:
            return
        except TurnFailed as exc:
            log.warning("turn failed: %s", exc)
            if self._session is s:
                s.error = str(exc)
                await self._abort_turn(s, str(exc), code="turn_failed", emit_error=False)
        except Exception as exc:
            log.exception("provider event consumer failed")
            if self._session is s:
                message = f"Provider 事件处理异常: {type(exc).__name__}"
                s.error = message
                await self._abort_turn(s, message, code="provider_error", emit_error=False)
        # A provider event loop that ends unexpectedly means the provider is gone.
        # Do not leave a zombie UI session whose next PTT would only fail on send.
        if self._session is s and not s.stopping:
            await self._handle_provider_stream_ended(s)

    async def _handle_provider_stream_ended(self, s: LiveSession) -> None:
        async with self._op_lock:
            if self._session is not s or s.stopping:
                return
            message = s.error or "Provider 会话已断开"
            s.stopping = True
            if s.turn is not None:
                await self._abort_turn(s, message, code="provider_error", emit_error=False)
            s.state = SessionState.IDLE
            s.error = message
            self._session = None
            await self._safe_close(s.provider)
            log.warning("session ended after provider stopped: %s reason=%s",
                        s.session_id, message[:200])
            await self._emit_error(message, code="provider_error")
            stopped_payload = self._state_payload(s, active=False)
            stopped_payload["reason"] = "provider_error"
            await self._emit_ui(ServerToUi.SESSION_STOPPED, stopped_payload)
            await self._broadcast_state(None)

    async def _handle_provider_event(self, s: LiveSession, ev: ProviderEvent) -> None:
        t = s.turn
        if t is None:
            if ev.type == ProviderEventType.PROVIDER_ERROR:
                s.error = ev.text or "Provider error"
                log.warning("provider error without active turn: %s",
                            s.error[:200])
                return
            log.debug("provider event without active turn: %s", ev.type)
            return
        typ = ev.type
        if typ == ProviderEventType.TRANSCRIPT_PARTIAL:
            await self._emit_ui(ServerToUi.TRANSCRIPT_PARTIAL, {
                "stream_id": t.stream_id, "text": ev.text or "", "simulated": ev.simulated,
                "provider": s.provider_name,
            })
        elif typ == ProviderEventType.TRANSCRIPT_FINAL:
            text = (ev.text or "").strip()
            await self._emit_ui(ServerToUi.TRANSCRIPT_FINAL, {
                "stream_id": t.stream_id, "text": text, "simulated": ev.simulated,
                "provider": s.provider_name,
            })
            if text:
                entry = self._add_entry(s, "user", text, provider=s.provider_name, simulated=ev.simulated)
                await self._emit_ui(ServerToUi.CONVERSATION_ENTRY, entry)
        elif typ == ProviderEventType.RESPONSE_TEXT_DELTA:
            if not ev.text:
                return
            if t.first_text_at is None:
                t.first_text_at = time.time()
            t.text_parts.append(ev.text)
            t.simulated = t.simulated or ev.simulated
            if s.provider_name == "mock" and not t.notice_sent:
                t.notice_sent = True
                entry = self._add_entry(
                    s, "system",
                    "【模拟模式】MockProvider 不进行语音识别；以下为固定的模拟文本与预置测试音频。",
                    provider="mock", simulated=True,
                )
                await self._emit_ui(ServerToUi.CONVERSATION_ENTRY, entry)
            await self._emit_ui(ServerToUi.RESPONSE_TEXT_DELTA, {
                "stream_id": t.stream_id,
                "delta": ev.text,
                "text": "".join(t.text_parts),
                "simulated": ev.simulated,
                "provider": s.provider_name,
            })
        elif typ == ProviderEventType.RESPONSE_AUDIO_CHUNK:
            chunk = ev.audio
            if not chunk:
                return
            if t.first_audio_at is None:
                t.first_audio_at = time.time()
            t.simulated = t.simulated or ev.simulated
            if t.playback_task is None:
                await self._start_playback(s, t)
            assert t.audio_queue is not None
            await t.audio_queue.put(chunk)
        elif typ == ProviderEventType.TOOL_CALLS:
            await self._handle_tool_calls(s, t, ev)
        elif typ == ProviderEventType.RESPONSE_COMPLETED:
            t.provider_completed = True
            t.simulated = t.simulated or ev.simulated
            t.final_text = ev.text if ev.text else "".join(t.text_parts)
            t.provider_metadata = dict(ev.metadata or {})
            if t.playback_task is not None:
                assert t.audio_queue is not None
                await t.audio_queue.put(None)
                try:
                    await asyncio.wait_for(asyncio.shield(t.playback_task), timeout=30.0)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    raise TurnFailed(f"设备播放失败: {type(exc).__name__}") from exc
            await self._finalize_turn(s, t)
        elif typ == ProviderEventType.PROVIDER_ERROR:
            message = ev.text or "Provider error"
            log.warning("provider error: %s", message[:200])
            s.error = message
            await self._abort_turn(s, message, code="provider_error", emit_error=False)

    # ================= safe robot skills =================
    async def _drain_playback_before_tool(self, s: LiveSession, t: Turn) -> None:
        """Finish any preamble audio from a tool-call response before acting.

        A Qwen response may contain both normal speech and function calls.  We
        stream any such preamble to the speaker immediately, so it must finish
        before a device-side quack (or the next response) can use the exclusive
        audio path.  The playback sender already sends ``playback.stop`` and
        waits for ``audio.playback.finished``; here we only end that response's
        queue and reset for a possible follow-up response in the same turn.
        """
        task = t.playback_task
        if task is None:
            return
        if t.audio_queue is None:
            return
        await t.audio_queue.put(None)
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=30.0)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            raise TurnFailed(f"设备播放失败: {type(exc).__name__}") from exc
        self._router.end_playback()
        t.playback_task = None
        t.audio_queue = None
        t.playback_started_future = None
        t.playback_finished_future = None
        # A follow-up response may generate more audio.  It must use a fresh
        # stream id because the bridge's previous playback session has ended.
        t.playback_stream_id = "pb-" + uuid.uuid4().hex[:16]

    async def _handle_tool_calls(self, s: LiveSession, t: Turn, ev: ProviderEvent) -> None:
        raw_calls = (ev.metadata or {}).get("tool_calls")
        if not isinstance(raw_calls, list) or not raw_calls:
            raise TurnFailed("provider sent tool.calls without any calls")
        await self._drain_playback_before_tool(s, t)
        s.state = SessionState.PROCESSING
        await self._broadcast_state(s)

        budget_exhausted = t.tool_rounds >= MAX_TOOL_ROUNDS_PER_TURN
        outputs: list[dict[str, str]] = []
        for index, call in enumerate(raw_calls):
            if not isinstance(call, dict):
                continue
            call_id = call.get("call_id")
            if not isinstance(call_id, str) or not call_id:
                continue
            name = call.get("name") if isinstance(call.get("name"), str) else ""
            if budget_exhausted or index >= MAX_TOOL_CALLS_PER_RESPONSE:
                result = {
                    "ok": False,
                    "skill": name,
                    "code": "tool_limit",
                    "message": "本轮技能调用次数已达上限，请不要继续调用工具，直接用一句话回应用户。",
                }
            else:
                raw_args = call.get("arguments")
                if isinstance(raw_args, dict):
                    arguments: Any = raw_args
                elif raw_args is None or raw_args == "":
                    arguments = {}
                else:
                    try:
                        arguments = json.loads(str(raw_args))
                    except (TypeError, ValueError):
                        arguments = None
                if not isinstance(arguments, dict):
                    result = {
                        "ok": False,
                        "skill": name,
                        "code": "invalid_arguments",
                        "message": "技能参数不是合法的 JSON 对象。",
                    }
                else:
                    result = await self._skills.execute(name, arguments)
            outputs.append({
                "call_id": call_id,
                "output": json.dumps(result, ensure_ascii=False),
            })
        if not outputs:
            raise TurnFailed("provider sent function calls without call_id")
        if not budget_exhausted:
            t.tool_rounds += 1
        try:
            await s.provider.send_tool_results(outputs)
        except Exception as exc:
            log.warning("provider tool callback failed: %s", type(exc).__name__)
            raise TurnFailed("无法把技能结果交回给 Provider") from exc

    async def _start_playback(self, s: LiveSession, t: Turn) -> None:
        if t.playback_task is not None:
            return
        loop = asyncio.get_running_loop()
        t.playback_started_future = loop.create_future()
        t.playback_finished_future = loop.create_future()
        t.audio_queue = asyncio.Queue(maxsize=250)
        self._router.begin_playback(t.playback_stream_id)
        t.playback_task = asyncio.create_task(
            self._playback_sender(s, t), name=f"playback-{t.stream_id[:12]}"
        )
        s.state = SessionState.PLAYING
        await self._broadcast_state(s)
        try:
            await self._device.send_playback_start(t.playback_stream_id)
            await asyncio.wait_for(asyncio.shield(t.playback_started_future), timeout=5.0)
        except Exception as exc:
            raise TurnFailed(f"无法启动设备播放: {type(exc).__name__}") from exc

    async def _playback_sender(self, s: LiveSession, t: Turn) -> None:
        try:
            assert t.playback_started_future is not None and t.audio_queue is not None
            await asyncio.wait_for(asyncio.shield(t.playback_started_future), timeout=5.0)
            seq = 0
            while True:
                chunk = await t.audio_queue.get()
                if chunk is None:
                    break
                frame = self._router.make_playback_frame(seq, chunk)
                await self._device.send_binary(frame)
                t.playback_frames_sent += 1
                t.playback_bytes_sent += len(chunk)
                seq += 1
            await self._device.send_playback_end(t.playback_stream_id, reason="finished")
            assert t.playback_finished_future is not None
            payload = await asyncio.wait_for(asyncio.shield(t.playback_finished_future), timeout=20.0)
            reason = payload.get("reason") if isinstance(payload, dict) else None
            if reason not in (None, "finished"):
                raise TurnFailed(f"设备播放异常结束: {reason}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            t.playback_error = str(exc)
            if t.playback_finished_future is not None and not t.playback_finished_future.done():
                t.playback_finished_future.set_exception(TurnFailed(str(exc)))
            raise

    async def _finalize_turn(self, s: LiveSession, t: Turn) -> None:
        text = (t.final_text or "").strip() or "（无文本响应）"
        metrics = self._turn_metrics(s, t)
        s.last_metrics = metrics
        s.turns_completed += 1
        s.state = SessionState.IDLE
        s.error = None
        entry = self._add_entry(
            s, "assistant", text, provider=s.provider_name, simulated=t.simulated,
            metadata={"stream_id": t.stream_id, "metrics": metrics},
        )
        await self._emit_ui(ServerToUi.RESPONSE_COMPLETED, {
            "stream_id": t.stream_id, "text": text, "simulated": t.simulated,
            "provider": s.provider_name, "metrics": metrics, "entry": entry,
        })
        await self._emit_ui(ServerToUi.CONVERSATION_ENTRY, entry)
        await self._cleanup_turn(s, t)
        await self._broadcast_state(s)
        log.info("turn completed: %s text_len=%d audio_play_ms=%s", t.stream_id, len(text),
                 metrics.get("timing", {}).get("total_ms"))

    def _turn_metrics(self, s: LiveSession, t: Turn) -> dict[str, Any]:
        now = time.time()
        def ms(a: float | None, b: float | None) -> int | None:
            if a is None or b is None:
                return None
            return int(round((a - b) * 1000))
        timing = {
            "capture_ready_ms": ms(t.capture_ready_at, t.created_at),
            "capture_stopped_ms": ms(t.capture_stopped_at, t.created_at),
            "first_text_ms": ms(t.first_text_at, t.capture_stopped_at),
            "first_audio_ms": ms(t.first_audio_at, t.capture_stopped_at),
            "total_ms": ms(now, t.capture_stopped_at),
        }
        return {
            "stream_id": t.stream_id,
            "provider": s.provider_name,
            "simulated": t.simulated,
            "capture_frames": t.frames_received,
            "capture_bytes": t.bytes_received,
            "capture_seconds": round(t.bytes_received / BYTES_PER_SECOND, 3),
            "capture_quality": t.capture_quality,
            "playback_frames": t.playback_frames_sent,
            "playback_bytes": t.playback_bytes_sent,
            "playback_seconds": round(t.playback_bytes_sent / BYTES_PER_SECOND, 3),
            "timing": timing,
            "provider_metadata": {
                k: v for k, v in (t.provider_metadata or {}).items()
                if isinstance(v, (str, int, float, bool, type(None)))
            },
        }

    # ================= cleanup =================
    async def _cleanup_turn(self, s: LiveSession, t: Turn) -> None:
        self._router.end_capture()
        self._router.end_playback()
        task = t.playback_task
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        if s.turn is t:
            s.turn = None

    def _cleanup_turn_sync(self, s: LiveSession, t: Turn) -> None:
        self._router.end_capture()
        self._router.end_playback()
        if t.playback_task is not None and not t.playback_task.done():
            t.playback_task.cancel()
        if s.turn is t:
            s.turn = None

    async def _abort_turn(self, s: LiveSession, message: str, *, code: str = "turn_failed",
                          emit_error: bool = True, send_stop: bool = False) -> None:
        t = s.turn
        if t is not None:
            # Best effort: release the ALSA device on the robot even when a
            # provider error or frame validation error aborts the turn.
            if self._device.online:
                if s.state in (SessionState.PREPARING, SessionState.RECORDING):
                    try:
                        await self._device.send_capture_stop(t.stream_id, reason="error")
                    except Exception:
                        pass
                if t.playback_task is not None:
                    try:
                        await self._device.send_playback_end(t.playback_stream_id, reason="error")
                    except Exception:
                        pass
            await self._cleanup_turn(s, t)
        s.state = SessionState.IDLE
        s.error = message
        if emit_error:
            await self._emit_error(message, code=code)
        await self._broadcast_state(s)
        log.info("turn aborted: %s", message[:160])
