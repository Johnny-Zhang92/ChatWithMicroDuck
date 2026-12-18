"""Device Manager: /ws/device authentication, registration, heartbeat, routing."""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
import uuid
from typing import Any
from datetime import datetime, timezone

from fastapi import WebSocket, WebSocketDisconnect

from app.config import Settings
from app.core.audio_router import CHUNK_MS, TRANSPORT_CHANNELS, TRANSPORT_SAMPLE_FORMAT, TRANSPORT_SAMPLE_RATE
from app.core.event_manager import UIBus
from app.models.events import (
    DeviceToServer,
    ProtocolError,
    ServerToDevice,
    ServerToUi,
    make_message,
    parse_message,
)

log = logging.getLogger(__name__)


class DeviceOffline(RuntimeError):
    pass


def _iso(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts if ts is not None else time.time(), tz=timezone.utc).isoformat()


class DeviceConnection:
    def __init__(self, websocket: WebSocket, device_id: str, hello: dict[str, Any]) -> None:
        self.websocket = websocket
        self.device_id = device_id
        self.info = hello
        self.connected_at = time.time()
        self.last_seen = time.monotonic()
        self.alive = True
        self.send_lock = asyncio.Lock()
        self.monitor_task: asyncio.Task | None = None
        self.status_payload: dict[str, Any] | None = None

    async def send_json(self, type_: str, payload: dict[str, Any] | None = None) -> None:
        message = make_message(type_, payload or {})
        text = json.dumps(message, ensure_ascii=False)
        async with self.send_lock:
            if not self.alive:
                raise DeviceOffline("device connection is closed")
            await self.websocket.send_text(text)

    async def send_binary(self, data: bytes) -> None:
        async with self.send_lock:
            if not self.alive:
                raise DeviceOffline("device connection is closed")
            await self.websocket.send_bytes(data)


class DeviceManager:
    def __init__(self, settings: Settings, ui_bus: UIBus) -> None:
        self._settings = settings
        self._ui = ui_bus
        self._conn: DeviceConnection | None = None
        self._session_manager: Any = None  # SessionManager, attached in main.lifespan

    def attach_session_manager(self, session_manager: Any) -> None:
        self._session_manager = session_manager

    # ---------- status ----------
    @property
    def online(self) -> bool:
        return self._conn is not None and self._conn.alive

    @property
    def device_id(self) -> str | None:
        return self._conn.device_id if self._conn else None

    def snapshot(self) -> dict[str, Any]:
        conn = self._conn
        if conn is None or not conn.alive:
            return {"online": False, "device_id": None, "name": None, "info": None,
                    "connected_at": None, "last_seen_ago_ms": None, "status": None}
        return {
            "online": True,
            "device_id": conn.device_id,
            "name": conn.info.get("name") or conn.device_id,
            "info": conn.info,
            "connected_at": _iso(conn.connected_at),
            "last_seen_ago_ms": round((time.monotonic() - conn.last_seen) * 1000),
            "status": conn.status_payload,
        }

    # ---------- /ws/device ----------
    def _authorized(self, header_value: str | None) -> bool:
        expected = self._settings.device_token
        if not expected:
            return False
        if not header_value or not header_value.lower().startswith("bearer "):
            return False
        supplied = header_value[7:].strip()
        return secrets.compare_digest(supplied, expected)

    async def run_device_websocket(self, websocket: WebSocket) -> None:
        header = websocket.headers.get("authorization")
        if not self._authorized(header):
            log.warning("device websocket rejected: missing/invalid bearer token")
            await websocket.accept()
            await websocket.close(code=4401, reason="unauthorized")
            return
        await websocket.accept()
        conn: DeviceConnection | None = None
        try:
            first = await asyncio.wait_for(websocket.receive(), timeout=5.0)
            if first.get("type") == "websocket.disconnect":
                return
            raw = first.get("text")
            if raw is None:
                await websocket.close(code=4400, reason="hello text message required")
                return
            try:
                env = parse_message(raw)
            except ProtocolError as exc:
                send = json.dumps(make_message(ServerToDevice.ERROR, {"code": "BAD_PROTOCOL", "message": str(exc)}))
                await websocket.send_text(send)
                await websocket.close(code=4400, reason="bad protocol")
                return
            if env.type != DeviceToServer.HELLO:
                await websocket.close(code=4400, reason="device.hello required first")
                return
            hello = dict(env.payload)
            device_id = str(hello.get("device_id") or self._settings.device_id).strip()
            if not device_id:
                await websocket.close(code=4400, reason="device_id required")
                return
            hello["device_id"] = device_id
            conn = DeviceConnection(websocket, device_id, hello)

            # Replace a previous connection for the same (single) device.
            old = self._conn
            if old is not None and old is not conn:
                old.alive = False
                if old.monitor_task:
                    old.monitor_task.cancel()
                try:
                    await old.websocket.close(code=4409, reason="replaced by a newer connection")
                except Exception:
                    pass
            self._conn = conn
            log.info("device connected: %s (%s)", device_id, hello.get("version"))
            await conn.send_json(
                ServerToDevice.WELCOME,
                {
                    "server_time": _iso(),
                    "heartbeat_interval_ms": self._settings.heartbeat_interval_ms,
                    "device_timeout_seconds": self._settings.device_timeout_seconds,
                    "protocol_version": 1,
                    "audio_format": {
                        "sample_rate": TRANSPORT_SAMPLE_RATE,
                        "channels": TRANSPORT_CHANNELS,
                        "sample_format": TRANSPORT_SAMPLE_FORMAT,
                        "chunk_ms": CHUNK_MS,
                    },
                },
            )
            conn.monitor_task = asyncio.create_task(self._monitor(conn), name=f"device-monitor-{device_id}")
            await self._broadcast_device_status()
            if self._session_manager is not None:
                await self._session_manager.on_device_connected(device_id)

            while True:
                msg = await websocket.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                conn.last_seen = time.monotonic()
                data = msg.get("bytes")
                text = msg.get("text")
                if data is not None:
                    if self._session_manager is not None:
                        await self._session_manager.handle_device_binary(device_id, data)
                elif text is not None:
                    await self._handle_message(conn, text)
        except WebSocketDisconnect:
            pass
        except asyncio.TimeoutError:
            log.warning("device did not send device.hello in time")
            try:
                await websocket.close(code=4408, reason="hello timeout")
            except Exception:
                pass
        except Exception:
            log.exception("device websocket error")
            try:
                await websocket.close(code=1011)
            except Exception:
                pass
        finally:
            if conn is not None:
                await self._cleanup(conn)

    async def _cleanup(self, conn: DeviceConnection) -> None:
        conn.alive = False
        if conn.monitor_task and not conn.monitor_task.done():
            conn.monitor_task.cancel()
        if self._conn is conn:
            self._conn = None
            log.info("device disconnected: %s", conn.device_id)
            await self._broadcast_device_status()
            if self._session_manager is not None:
                await self._session_manager.on_device_disconnected(conn.device_id)

    async def _monitor(self, conn: DeviceConnection) -> None:
        timeout = self._settings.device_timeout_seconds
        ping_every = max(10.0, self._settings.heartbeat_interval_ms / 1000.0 * 2)
        last_ping = time.monotonic()
        try:
            while conn.alive:
                await asyncio.sleep(1.0)
                now = time.monotonic()
                if now - conn.last_seen > timeout:
                    log.warning("device heartbeat timeout (%s)", conn.device_id)
                    try:
                        await conn.websocket.close(code=4408, reason="heartbeat timeout")
                    except Exception:
                        pass
                    return
                if now - last_ping > ping_every:
                    last_ping = now
                    try:
                        await conn.send_json(ServerToDevice.PING, {"ping_id": uuid.uuid4().hex})
                    except Exception:
                        return
        except asyncio.CancelledError:
            return

    async def _handle_message(self, conn: DeviceConnection, raw: str) -> None:
        try:
            env = parse_message(raw)
        except ProtocolError as exc:
            await self._send_server_error(conn, "BAD_PROTOCOL", str(exc))
            return
        p = env.payload
        if env.type == DeviceToServer.HELLO:
            # duplicate hello on an open connection: accept updated info only
            conn.info.update(p)
            return
        if env.type in (DeviceToServer.HEARTBEAT, DeviceToServer.STATUS):
            conn.status_payload = p
            await self._broadcast_device_status()
            return
        if env.type == DeviceToServer.PONG:
            return
        if self._session_manager is None:
            await self._send_server_error(conn, "NOT_READY", "session manager unavailable")
            return
        if env.type == DeviceToServer.CAPTURE_READY:
            await self._session_manager.handle_capture_ready(p)
        elif env.type == DeviceToServer.CAPTURE_STARTED:
            await self._session_manager.handle_capture_started(p)
        elif env.type == DeviceToServer.CAPTURE_STOPPED:
            await self._session_manager.handle_capture_stopped(p)
        elif env.type == DeviceToServer.PLAYBACK_STARTED:
            await self._session_manager.handle_playback_started(p)
        elif env.type == DeviceToServer.PLAYBACK_FINISHED:
            await self._session_manager.handle_playback_finished(p)
        elif env.type == DeviceToServer.ERROR:
            await self._session_manager.handle_device_error(p)
        else:
            log.warning("unknown device message type: %s", env.type)
            await self._send_server_error(conn, "UNKNOWN_TYPE", env.type)

    async def _send_server_error(self, conn: DeviceConnection, code: str, message: str) -> None:
        try:
            await conn.send_json(ServerToDevice.ERROR, {"code": code, "message": message[:400]})
        except Exception:
            pass

    async def _broadcast_device_status(self) -> None:
        try:
            await self._ui.broadcast_event(ServerToUi.DEVICE_STATUS, {"online": self.online, "device": self.snapshot()})
        except Exception:
            log.debug("device status broadcast failed", exc_info=True)

    # ---------- server -> device commands ----------
    def _require(self) -> DeviceConnection:
        if self._conn is None or not self._conn.alive:
            raise DeviceOffline("Microduck is offline")
        return self._conn

    async def send_json(self, type_: str, payload: dict[str, Any] | None = None) -> None:
        conn = self._require()
        try:
            await conn.send_json(type_, payload or {})
        except Exception as exc:
            raise DeviceOffline(f"could not send {type_} to device: {type(exc).__name__}") from exc

    async def send_binary(self, data: bytes) -> None:
        conn = self._require()
        try:
            await conn.send_binary(data)
        except Exception as exc:
            raise DeviceOffline(f"could not send audio to device: {type(exc).__name__}") from exc

    async def send_capture_start(self, stream_id: str, discard_ms: int = 300) -> None:
        await self.send_json(
            ServerToDevice.CAPTURE_START,
            {
                "stream_id": stream_id,
                "discard_ms": discard_ms,
                "format": {
                    "sample_rate": TRANSPORT_SAMPLE_RATE,
                    "channels": TRANSPORT_CHANNELS,
                    "sample_format": TRANSPORT_SAMPLE_FORMAT,
                    "chunk_ms": CHUNK_MS,
                },
            },
        )

    async def send_capture_stop(self, stream_id: str, reason: str = "user_stop") -> None:
        await self.send_json(ServerToDevice.CAPTURE_STOP, {"stream_id": stream_id, "reason": reason})

    async def send_playback_start(self, stream_id: str) -> None:
        await self.send_json(
            ServerToDevice.PLAYBACK_START,
            {
                "stream_id": stream_id,
                "format": {
                    "sample_rate": TRANSPORT_SAMPLE_RATE,
                    "channels": TRANSPORT_CHANNELS,
                    "sample_format": TRANSPORT_SAMPLE_FORMAT,
                    "chunk_ms": CHUNK_MS,
                },
            },
        )

    async def send_playback_end(self, stream_id: str, reason: str = "finished") -> None:
        await self.send_json(ServerToDevice.PLAYBACK_STOP, {"stream_id": stream_id, "reason": reason})
