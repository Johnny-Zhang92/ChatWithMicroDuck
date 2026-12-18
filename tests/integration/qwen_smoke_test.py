#!/usr/bin/env python
"""Stage-1 Qwen-Audio-Realtime smoke test (no Microduck required).

This script checks the provider configuration first.  If any prerequisite is
missing it records status=BLOCKED and exits 2 without opening a network
connection.  With a complete local configuration it:

  1. opens a Qwen-Audio-Realtime session (session.created -> session.update ->
     session.updated, with PTT turn_detection=null and 16 kHz PCM input /
     24 kHz PCM output);
  2. uploads a freshly generated, non-sensitive test phrase (24 kHz WAV input,
     which the provider resamples to 16 kHz);
  3. sends input_audio_buffer.commit and response.create;
  4. collects the model text, audio deltas and response.done;
  5. writes the recorded result JSON (including masked endpoint, region, model,
     timing, event sequence, audio byte count and any error) to --out.

This is only an API smoke test.  It does not evaluate model understanding or
speech quality; those need a manual listen.  Run it with the backend venv, e.g.::

  backend\\.venv\\Scripts\\python.exe tests\\integration\\qwen_smoke_test.py \\
      --wav tests\\integration\\assets\\qwen_smoke_zh.wav \\
      --out docs\\evidence\\m1_1-qwen-smoke-zh.json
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.models.events import ProviderEventType  # noqa: E402
from app.providers.qwen_realtime import QwenRealtimeProvider  # noqa: E402

SAMPLE_RATE = 24000
SAMPLE_WIDTH = 2
CHANNELS = 1


def _redact(text: str, settings: Settings) -> str:
    for secret in (settings.qwen_api_key, settings.qwen_workspace_id):
        if secret:
            text = text.replace(secret, "<redacted>")
    return text


def load_wav(path: Path) -> tuple[bytes, float]:
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (
            SAMPLE_RATE,
            CHANNELS,
            SAMPLE_WIDTH,
        ):
            raise ValueError(
                "smoke WAV must be 24 kHz mono 16-bit PCM; got "
                f"{w.getframerate()} Hz / {w.getnchannels()} ch / {w.getsampwidth() * 8}-bit"
            )
        frames = w.readframes(w.getnframes())
    return frames, len(frames) / (SAMPLE_RATE * SAMPLE_WIDTH)


def write_result(path: str | None, result: dict) -> None:
    if path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


async def run_real(
    settings: Settings,
    wav: Path,
    timeout: float,
    save_audio: str | None,
    linger_ms: int = 0,
) -> tuple[int, dict]:
    provider = QwenRealtimeProvider(settings)
    status = provider.status()
    details = status.get("details") or {}
    pcm, seconds = load_wav(wav)
    result: dict = {
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "RUNNING",
        "region": settings.qwen_region,
        "model": settings.qwen_model,
        "workspace_configured": bool(settings.qwen_workspace_id),
        "api_key_configured": bool(settings.qwen_api_key),
        "endpoint_template": details.get("endpoint_template"),
        "sdk_version": details.get("sdk_version"),
        "wav": str(wav),
        "wav_seconds": round(seconds, 3),
        "input_to_provider": "24 kHz mono S16_LE (resampled to 16 kHz inside the provider)",
        "provider_input_sample_rate": 16000,
        "provider_output_sample_rate": 24000,
        "network_attempted": False,
        "handshake": {},
        "upload": {},
        "response": {},
        "error": None,
    }
    audio_out = bytearray()
    completed = None
    error_event = None
    timed_out = False
    first_text_ms = None
    first_audio_ms = None
    text = ""
    event_types: list[str] = []

    try:
        result["network_attempted"] = True
        t0 = time.perf_counter()
        await provider.connect()
        connect_ms = (time.perf_counter() - t0) * 1000
        t1 = time.perf_counter()
        await provider.start_session("smoke-" + uuid.uuid4().hex[:12])
        handshake_ms = (time.perf_counter() - t1) * 1000
        result["handshake"] = {
            "status": "ok",
            "session_created_observed": True,
            "session_updated_observed": True,
            "connect_ms": round(connect_ms, 1),
            "start_session_ms": round(handshake_ms, 1),
        }
        result["upload"] = {
            "frames_24k_20ms": (len(pcm) + 959) // 960,
            "bytes_24k": len(pcm),
            "seconds_24k": round(seconds, 3),
            "provider_input_seconds_16k": round(seconds, 3),
        }
        t_up = time.perf_counter()
        seq = 0
        for offset in range(0, len(pcm), 960):
            await provider.send_audio(pcm[offset:offset + 960], seq)
            seq += 1
        upload_ms = (time.perf_counter() - t_up) * 1000
        t_response = time.perf_counter()
        await provider.finish_input()
        response_send_ms = (time.perf_counter() - t_response) * 1000
        result["upload"]["upload_ms"] = round(upload_ms, 1)
        result["upload"]["finish_input_ms"] = round(response_send_ms, 1)
        try:
            async with asyncio.timeout(timeout):
                async for ev in provider.receive_events():
                    event_types.append(ev.type)
                    if ev.type == ProviderEventType.RESPONSE_TEXT_DELTA:
                        if ev.text:
                            text += ev.text
                            if first_text_ms is None:
                                first_text_ms = round((time.perf_counter() - t_response) * 1000, 1)
                    elif ev.type == ProviderEventType.RESPONSE_AUDIO_CHUNK:
                        if ev.audio:
                            audio_out.extend(ev.audio)
                            if first_audio_ms is None:
                                first_audio_ms = round((time.perf_counter() - t_response) * 1000, 1)
                    elif ev.type == ProviderEventType.RESPONSE_COMPLETED:
                        completed = ev
                        break
                    elif ev.type == ProviderEventType.PROVIDER_ERROR:
                        error_event = ev
                        break
        except TimeoutError:
            timed_out = True
        late_events: list[dict] = []
        if completed is not None and linger_ms > 0:
            try:
                async with asyncio.timeout(linger_ms / 1000.0):
                    async for ev in provider.receive_events():
                        late_events.append({
                            "type": ev.type,
                            "text": ev.text if ev.type in (
                                ProviderEventType.TRANSCRIPT_PARTIAL,
                                ProviderEventType.TRANSCRIPT_FINAL,
                            ) else None,
                        })
            except TimeoutError:
                pass
        result["response"] = {
            "event_types": event_types,
            "first_text_ms_from_response_create": first_text_ms,
            "first_audio_ms_from_response_create": first_audio_ms,
            "text": text,
            "audio_chunks": sum(1 for t in event_types if t == ProviderEventType.RESPONSE_AUDIO_CHUNK),
            "audio_bytes": len(audio_out),
            "audio_seconds_24k": round(len(audio_out) / 48000.0, 3),
            "completed": completed is not None,
            "status_metadata": (completed.metadata if completed is not None else None),
            "late_events_after_completed": late_events,
            "linger_ms": linger_ms,
        }
        if save_audio and audio_out:
            out = Path(save_audio)
            out.parent.mkdir(parents=True, exist_ok=True)
            with wave.open(str(out), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(24000)
                w.writeframes(bytes(audio_out))
        if error_event is not None:
            result["status"] = "FAILED"
            result["error"] = _redact(error_event.text or "provider error", settings)
            return 1, result
        if timed_out:
            result["status"] = "FAILED"
            result["error"] = f"timeout after {timeout:.0f}s waiting for response"
            return 1, result
        if completed is None:
            result["status"] = "FAILED"
            result["error"] = "stream ended before response.completed"
            return 1, result
        result["status"] = "COMPLETED"
        result["manual_quality_review_required"] = True
        return 0, result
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
    ap.add_argument("--wav", default=str(ROOT / "tests" / "integration" / "assets" / "qwen_smoke_zh.wav"))
    ap.add_argument("--out", default=None, help="write the result JSON here")
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--save-audio", default=None, help="optional 24 kHz answer WAV")
    ap.add_argument("--linger-ms", type=int, default=0,
                    help="after response.completed, keep listening for this many ms (diagnostic)")
    args = ap.parse_args()

    settings = Settings.from_env()
    provider = QwenRealtimeProvider(settings)
    status = provider.status()
    details = status.get("details") or {}
    if not status["available"]:
        result = {
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "status": "BLOCKED",
            "reason": status.get("reason"),
            "region": settings.qwen_region,
            "model": settings.qwen_model,
            "workspace_configured": bool(settings.qwen_workspace_id),
            "api_key_configured": bool(settings.qwen_api_key),
            "endpoint_template": details.get("endpoint_template"),
            "sdk_version": details.get("sdk_version"),
            "network_attempted": False,
            "note": "No Qwen network connection was attempted; the required local configuration is incomplete.",
        }
        write_result(args.out, result)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2
    try:
        code, result = asyncio.run(
            run_real(settings, Path(args.wav), args.timeout, args.save_audio, args.linger_ms)
        )
    except Exception as exc:
        code = 1
        result = {
            "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "status": "FAILED",
            "error": _redact(f"{type(exc).__name__}: {exc}", settings),
            "region": settings.qwen_region,
            "model": settings.qwen_model,
        }
    write_result(args.out, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
