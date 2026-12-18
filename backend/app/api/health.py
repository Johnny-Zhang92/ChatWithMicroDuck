"""HTTP API: service health and provider status."""
from __future__ import annotations

import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api")


@router.get("/health")
async def health(request: Request) -> dict:
    app_state = request.app.state
    return {
        "status": "ok",
        "version": app_state.version,
        "time": datetime.now(timezone.utc).isoformat(),
        "uptime_seconds": round(time.time() - app_state.started_at, 3),
        "device_online": app_state.device_manager.online,
        "device": app_state.device_manager.snapshot(),
        "session": app_state.session_manager.snapshot(),
        "providers": app_state.provider_manager.statuses(),
        "config": app_state.settings.public_summary(),
    }


@router.get("/providers")
async def get_providers(request: Request) -> dict:
    return {"providers": request.app.state.provider_manager.statuses()}
