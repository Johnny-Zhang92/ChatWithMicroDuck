"""HTTP API: conversation session control."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.core.device_manager import DeviceOffline
from app.core.session_manager import SessionConflict, SessionError, SessionManager

router = APIRouter(prefix="/api/session")


def _sm(request: Request) -> SessionManager:
    return request.app.state.session_manager


class SessionStartRequest(BaseModel):
    provider: str | None = None


@router.get("")
async def get_session(request: Request) -> dict:
    return _sm(request).snapshot()


@router.post("/start")
async def start_session(request: Request, payload: SessionStartRequest | None = None) -> dict:
    provider = payload.provider if payload else None
    try:
        return await _sm(request).start_session(provider)
    except DeviceOffline as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SessionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SessionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/stop")
async def stop_session(request: Request) -> dict:
    return await _sm(request).stop_session("api_request")
