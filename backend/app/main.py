"""FastAPI application entrypoint.

Run from the backend directory with its virtual environment:
    backend\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
from __future__ import annotations

import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api import device as device_api
from app.api import health as health_api
from app.api import session as session_api
from app.config import PROJECT_ROOT, Settings
from app.core.audio_router import AudioRouter
from app.core.device_manager import DeviceManager, DeviceOffline
from app.core.event_manager import UIBus
from app.core.session_manager import SessionConflict, SessionError, SessionManager
from app.models.events import (
    ProtocolError,
    ServerToUi,
    UiToServer,
    make_message,
    parse_message,
)
from app.providers.manager import ProviderManager

APP_VERSION = "0.1.0"
log = logging.getLogger(__name__)


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def _ui_state(app: FastAPI) -> dict[str, Any]:
    return {
        "device": app.state.device_manager.snapshot(),
        "session": app.state.session_manager.snapshot(),
        "providers": app.state.provider_manager.statuses(),
        "default_provider": app.state.provider_manager.default_name(),
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = configured or Settings.from_env()
        _configure_logging(s.log_level)
        app.state.settings = s
        app.state.version = APP_VERSION
        app.state.started_at = time.time()
        app.state.ui_bus = UIBus()
        app.state.audio_router = AudioRouter(s)
        app.state.device_manager = DeviceManager(s, app.state.ui_bus)
        app.state.provider_manager = ProviderManager(s)
        app.state.session_manager = SessionManager(
            s, app.state.device_manager, app.state.audio_router,
            app.state.ui_bus, app.state.provider_manager,
        )
        app.state.device_manager.attach_session_manager(app.state.session_manager)
        statuses = {p["name"]: p for p in app.state.provider_manager.statuses()}
        log.info(
            "Microduck AI Companion backend %s starting on %s:%s (provider=%s, device_token=%s, qwen=%s)",
            APP_VERSION, s.host, s.port, s.provider,
            "configured" if s.device_token else "MISSING",
            "available" if statuses.get("qwen", {}).get("available") else "BLOCKED",
        )
        if not s.device_token:
            log.warning("MICRODUCK_DEVICE_TOKEN is not configured; /ws/device will reject every connection")
        yield
        try:
            await app.state.session_manager.stop_session("shutdown")
        except Exception:
            log.exception("error during session shutdown")

    app = FastAPI(title="Microduck AI Companion", version=APP_VERSION, lifespan=lifespan)
    app.state.settings = configured

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health_api.router)
    app.include_router(device_api.router)
    app.include_router(session_api.router)

    @app.websocket("/ws/ui")
    async def ui_websocket(websocket: WebSocket) -> None:
        await websocket.accept()
        ui_bus: UIBus = websocket.app.state.ui_bus
        await ui_bus.register(websocket)

        async def send(type_: str, payload: dict[str, Any] | None = None) -> None:
            await websocket.send_text(json.dumps(make_message(type_, payload or {}), ensure_ascii=False))

        try:
            welcome = {
                "server_time": datetime.now(timezone.utc).isoformat(),
                "protocol_version": 1,
                "heartbeat_interval_ms": websocket.app.state.settings.heartbeat_interval_ms,
                **_ui_state(websocket.app),
            }
            await send(ServerToUi.WELCOME, welcome)
            try:
                device_snapshot = websocket.app.state.device_manager.snapshot()
            except Exception:
                device_snapshot = None
            while True:
                msg = await websocket.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                text = msg.get("text")
                if text is None:
                    continue
                try:
                    env = parse_message(text)
                except ProtocolError as exc:
                    await send(ServerToUi.ERROR, {"code": "BAD_PROTOCOL", "message": str(exc)})
                    continue
                sm: SessionManager = websocket.app.state.session_manager
                try:
                    if env.type == UiToServer.HELLO:
                        await send(ServerToUi.NOTICE, {"message": "ui.hello received"})
                    elif env.type == UiToServer.PTT_START:
                        await sm.ptt_start(env.payload.get("provider"))
                    elif env.type == UiToServer.PTT_STOP:
                        await sm.ptt_stop()
                    elif env.type == UiToServer.SESSION_START:
                        await sm.start_session(env.payload.get("provider"))
                    elif env.type == UiToServer.SESSION_STOP:
                        await sm.stop_session("ui_request")
                    else:
                        await send(ServerToUi.ERROR, {"code": "UNKNOWN_UI_TYPE", "message": env.type})
                except (DeviceOffline, SessionConflict, SessionError) as exc:
                    await send(ServerToUi.ERROR, {"code": "request_failed", "message": str(exc)})
                except Exception as exc:  # keep the UI socket alive
                    log.exception("UI request failed")
                    await send(ServerToUi.ERROR, {"code": "internal_error", "message": type(exc).__name__})
        except WebSocketDisconnect:
            pass
        finally:
            await ui_bus.unregister(websocket)

    @app.get("/", include_in_schema=False)
    async def root() -> HTMLResponse:
        dist = PROJECT_ROOT / "web" / "dist"
        if (dist / "index.html").exists():
            return HTMLResponse((dist / "index.html").read_text(encoding="utf-8"))
        return HTMLResponse(
            "<!doctype html><html><body><h1>Microduck AI Companion</h1>"
            "<p>后端已运行，但前端尚未构建。请在 <code>web/</code> 目录执行 "
            "<code>pnpm install &amp;&amp; pnpm build</code>，然后刷新本页。</p>"
            "<p>API: <a href='/api/health'>/api/health</a></p></body></html>"
        )

    dist = PROJECT_ROOT / "web" / "dist"
    if (dist / "index.html").exists():
        app.mount("/", StaticFiles(directory=str(dist), html=True), name="web")

    return app


app = create_app()


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    s = Settings.from_env()
    uvicorn.run("app.main:app", host=s.host, port=s.port, log_level=s.log_level.lower())
