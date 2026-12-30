#!/usr/bin/env python
"""Stage-1 Function Calling smoke test for Qwen-Audio-Realtime.

This validates the provider's tool-call protocol only.  It never opens a
robotd socket, never moves the robot and never talks to the device bridge.
Synthetic SAPI speech asks the model to nod; every function_call_output is a
clearly labelled "smoke_only / no robot action executed" result so the test
cannot be mistaken for hardware validation.

Run with the backend venv from the repository root:

  backend\\.venv\\Scripts\\python.exe tests\\integration\\qwen_skill_smoke.py ^
      --wav tests\\integration\\assets\\qwen_skill_nod_zh.wav ^
      --out docs\\evidence\\qwen-tools-smoke-nod.json

The provider needs the local backend .env credentials.  No API key, workspace
id or unmasked endpoint is written to the result file.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.models.events import ProviderEventType  # noqa: E402
from app.providers.qwen_realtime import QwenRealtimeProvider  # noqa: E402

SAMPLE_RATE = 24000
CHANNELS = 1
SAMPLE_WIDTH = 2
MAX_TOOL_ROUNDS = 2


def _redact(text: str, settings: Settings) -> str:
    for secret in (settings.qwen_api_key, settings.qwen_workspace_id):
        if secret:
            text = text.replace(secret, "<redacted>")
    return text


def load_wav(path: Path) -> tuple[bytes, float]:
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (
            SAMPLE_RATE, CHANNELS, SAMPLE_WIDTH
        ):
            raise ValueError(
                f"smoke WAV must be 24 kHz mono 16-bit PCM; got "
                f"{w.getframerate()} Hz / {w.getnchannels()} ch / {w.getsampwidth() * 8}-bit"
            )
        pcm = w.readframes(w.getnframes())
    return pcm, len(pcm) / (SAMPLE_RATE * SAMPLE_WIDTH)


def write_result(path: str | None, result: dict[str, Any]) -> None:
    if path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )


async def run_smoke(settings: Settings, wav: Path, timeout: float) -> tuple[int, dict[str, Any]]:
    provider = QwenRealtimeProvider(settings)
    status = provider.status()
    details = status.get("details") or {}
    pcm, seconds = load_wav(wav)
    result: dict[str, Any] = {
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "RUNNING",
        "kind": "provider_function_calling_smoke_no_robot",
        "region": settings.qwen_region,
        "model": settings.qwen_model,
        "workspace_configured": bool(settings.qwen_workspace_id),
        "api_key_configured": bool(settings.qwen_api_key),
        "endpoint_template": details.get("endpoint_template"),
        "sdk_version": details.get("sdk_version"),
        "wav": str(wav),
        "wav_seconds": round(seconds, 3),
        "network_attempted": False,
        "tool_execution": "disabled (synthetic smoke_only outputs)",
        "tool_call_rounds": 0,
        "tool_calls": [],
        "tool_results_sent": 0,
        "event_types": [],
        "final_text": "",
        "audio_bytes": 0,
        "completed": False,
        "error": None,
    }
    text_parts: list[str] = []
    audio_bytes = 0
    error_event: str | None = None
    try:
        result["network_attempted"] = True
        await provider.connect()
        await provider.start_session("skill-smoke-" + uuid.uuid4().hex[:12])
        seq = 0
        for offset in range(0, len(pcm), 960):
            await provider.send_audio(pcm[offset:offset + 960], seq)
            seq += 1
        await provider.finish_input()

        async with asyncio.timeout(timeout):
            async for event in provider.receive_events():
                result["event_types"].append(event.type)
                if event.type == ProviderEventType.RESPONSE_TEXT_DELTA:
                    if event.text:
                        text_parts.append(event.text)
                elif event.type == ProviderEventType.RESPONSE_AUDIO_CHUNK:
                    if event.audio:
                        audio_bytes += len(event.audio)
                elif event.type == ProviderEventType.PROVIDER_ERROR:
                    error_event = event.text or "provider error"
                    break
                elif event.type == ProviderEventType.TOOL_CALLS:
                    calls = (event.metadata or {}).get("tool_calls") or []
                    result["tool_call_rounds"] += 1
                    round_number = result["tool_call_rounds"]
                    if round_number > MAX_TOOL_ROUNDS:
                        error_event = "model exceeded tool round budget in smoke test"
                        break
                    outputs = []
                    for call in calls:
                        if not isinstance(call, dict):
                            continue
                        call_id = str(call.get("call_id") or "")
                        name = str(call.get("name") or "")
                        arguments = str(call.get("arguments") or "")
                        result["tool_calls"].append({
                            "round": round_number,
                            "call_id": call_id,
                            "name": name,
                            "arguments": arguments[:1000],
                        })
                        if not call_id:
                            continue
                        outputs.append({
                            "call_id": call_id,
                            "output": json.dumps(
                                {
                                    "ok": False,
                                    "skill": name,
                                    "code": "smoke_only",
                                    "message": (
                                        "API smoke test only: no robot action was "
                                        "executed; the device was not contacted."
                                    ),
                                },
                                ensure_ascii=False,
                            ),
                        })
                    if not outputs:
                        error_event = "tool call arrived without a usable call_id"
                        break
                    result["tool_results_sent"] += len(outputs)
                    await provider.send_tool_results(outputs)
                elif event.type == ProviderEventType.RESPONSE_COMPLETED:
                    result["completed"] = True
                    break
        if error_event:
            result["status"] = "FAILED"
            result["error"] = _redact(error_event, settings)
        elif not result["completed"]:
            result["status"] = "FAILED"
            result["error"] = "stream ended before the final response.completed"
        else:
            result["status"] = "COMPLETED"
        result["final_text"] = "".join(text_parts)
        result["audio_bytes"] = audio_bytes
        result["audio_seconds_24k"] = round(audio_bytes / 48000.0, 3)
        return (0 if result["status"] == "COMPLETED" else 1), result
    except Exception as exc:
        result["status"] = "FAILED"
        result["error"] = _redact(f"{type(exc).__name__}: {exc}", settings)
        return 1, result
    finally:
        try:
            await provider.close()
        except Exception:
            pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--wav",
        default=str(ROOT / "tests" / "integration" / "assets" / "qwen_skill_nod_zh.wav"),
    )
    ap.add_argument("--out", default=None)
    ap.add_argument("--timeout", type=float, default=60.0)
    args = ap.parse_args()

    settings = Settings.from_env()
    status = QwenRealtimeProvider(settings).status()
    if not status["available"]:
        details = status.get("details") or {}
        result = {
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "status": "BLOCKED",
            "kind": "provider_function_calling_smoke_no_robot",
            "reason": status.get("reason"),
            "region": settings.qwen_region,
            "model": settings.qwen_model,
            "workspace_configured": bool(settings.qwen_workspace_id),
            "api_key_configured": bool(settings.qwen_api_key),
            "endpoint_template": details.get("endpoint_template"),
            "sdk_version": details.get("sdk_version"),
            "network_attempted": False,
        }
        write_result(args.out, result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2

    started = time.perf_counter()
    code, result = asyncio.run(run_smoke(settings, Path(args.wav), args.timeout))
    result["elapsed_s"] = round(time.perf_counter() - started, 3)
    write_result(args.out, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
