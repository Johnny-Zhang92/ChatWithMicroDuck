"""Device endpoints: HTTP status + the authenticated /ws/device WebSocket.

Authentication is an Authorization: Bearer header. The token is never accepted
from the URL and never logged.
"""
from __future__ import annotations

from fastapi import APIRouter, Request, WebSocket

router = APIRouter()


@router.get("/api/device")
async def get_device(request: Request) -> dict:
    return request.app.state.device_manager.snapshot()


@router.websocket("/ws/device")
async def device_websocket(websocket: WebSocket) -> None:
    await websocket.app.state.device_manager.run_device_websocket(websocket)
