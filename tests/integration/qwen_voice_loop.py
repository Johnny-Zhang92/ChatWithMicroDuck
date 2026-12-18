#!/usr/bin/env python
"""Real Qwen-Audio-Realtime PTT loop through the Web Console protocol (/ws/ui).

This is the live counterpart of m1_ui_client_test.py for the real AI provider.
It opens a Qwen session (provider="qwen"), presses PTT exactly like the Web
Console, waits for ``audio.capture.ready``, optionally plays a fresh 24 kHz WAV
prompt through the laptop speakers, releases PTT, and waits for the model's
transcript/answer audio to finish playing on the Microduck.

For a live human speaker, omit ``--wav``/``--manifest``: the script prints a cue
and holds PTT for ``--hold`` seconds.  For automated repeatable tests use
``--manifest`` with fresh synthetic prompts (see assets/qwen_voice/README.md).

Run with the laptop Python (websockets + winsound required):
  python tests/integration/qwen_voice_loop.py --wav tests/integration/assets/qwen_smoke_zh.wav ^
      --out docs/evidence/m1_1-qwen-live-one.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import uuid
import wave
from datetime import datetime
from pathlib import Path
from urllib import request as urlrequest

from websockets.sync.client import connect

try:
    import winsound  # type: ignore
except ImportError:  # pragma: no cover - non-Windows
    winsound = None


def make_message(type_: str, payload: dict | None = None) -> str:
    return json.dumps(
        {
            "version": 1,
            "type": type_,
            "message_id": uuid.uuid4().hex,
            "timestamp": int(time.time() * 1000),
            "payload": payload or {},
        },
        ensure_ascii=False,
    )


def wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (24000, 1, 2):
            raise ValueError(f"{path} is not 24 kHz mono 16-bit PCM")
        return w.getnframes() / w.getframerate()


def load_prompts(args) -> list[dict]:
    if args.manifest:
        manifest = Path(args.manifest)
        entries = json.loads(manifest.read_text(encoding="utf-8"))
        if not isinstance(entries, list):
            raise ValueError("manifest must be a JSON list")
        prompts: list[dict] = []
        for i, e in enumerate(entries, 1):
            wav = e.get("wav")
            if wav and not Path(wav).is_absolute():
                wav = str((manifest.parent / wav).resolve())
            prompts.append({
                "id": str(e.get("id") or f"prompt-{i}"),
                "lang": str(e.get("lang") or "unknown"),
                "text": str(e.get("text") or ""),
                "wav": wav,
            })
        return prompts
    if args.wav:
        p = Path(args.wav)
        return [{
            "id": p.stem,
            "lang": args.lang or "custom",
            "text": args.text or "",
            "wav": str(p),
        }]
    return [{
        "id": f"manual-{i}",
        "lang": args.lang or "manual",
        "text": "",
        "wav": None,
    } for i in range(1, args.turns + 1)]


def http_stop_session(http_base: str) -> None:
    req = urlrequest.Request(
        http_base.rstrip("/") + "/api/session/stop", data=b"{}", method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlrequest.urlopen(req, timeout=5) as resp:
            resp.read()
    except Exception as exc:
        print("could not stop prior session:", type(exc).__name__, flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:8000/ws/ui")
    ap.add_argument("--http-base", default="http://127.0.0.1:8000")
    ap.add_argument("--provider", default="qwen")
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--wav", default=None)
    ap.add_argument("--text", default="")
    ap.add_argument("--lang", default="")
    ap.add_argument("--turns", type=int, default=1, help="manual mode: number of PTT turns")
    ap.add_argument("--hold", type=float, default=4.0, help="manual mode / no-WAV hold seconds")
    ap.add_argument("--timeout", type=float, default=90.0)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "docs" / "evidence" / "m1_1-qwen-live.json"))
    args = ap.parse_args()

    prompts = load_prompts(args)
    if not prompts:
        raise SystemExit("no prompts")
    if not args.wav and not args.manifest and winsound is None and False:
        pass

    started_at = datetime.now().astimezone().isoformat(timespec="seconds")
    errors: list[dict] = []
    turns: list[dict] = []
    session_id = None

    http_stop_session(args.http_base)
    with connect(args.url, open_timeout=5, max_size=8 * 1024 * 1024) as ws:
        welcome = json.loads(ws.recv(timeout=5))
        wp = welcome.get("payload", {})
        device_online = (wp.get("device") or {}).get("online")
        if not device_online:
            raise SystemExit("Microduck is offline; cannot start a live PTT test")
        ws.send(make_message("session.start", {"provider": args.provider}))

        # Wait for our explicitly requested session to start.
        deadline = time.monotonic() + args.timeout
        provider_started = None
        while time.monotonic() < deadline:
            try:
                msg = json.loads(ws.recv(timeout=1))
            except TimeoutError:
                continue
            typ = msg.get("type")
            p = msg.get("payload") or {}
            if typ == "error":
                errors.append({"phase": "session.start", "error": p})
                break
            if typ == "session.started":
                session_id = p.get("session_id")
                provider_started = p
                break
        if provider_started is None:
            errors.append({"phase": "session.start", "error": "timeout waiting for session.started"})
        else:
            if str(provider_started.get("provider", "")).lower() != args.provider:
                errors.append({
                    "phase": "session.start",
                    "error": "unexpected provider",
                    "provider": provider_started.get("provider"),
                })

        for prompt in prompts if not errors else []:
            idx = len(turns) + 1
            rec: dict = {
                "turn": idx,
                "id": prompt["id"],
                "lang": prompt["lang"],
                "prompt_text": prompt["text"],
                "prompt_wav": prompt["wav"],
                "user_transcript": None,
                "assistant_text": None,
                "events": [],
            }
            t0 = time.perf_counter()
            ws.send(make_message("ptt.start", {"provider": args.provider}))
            ready_at = stop_at = completed_at = idle_at = None
            prompt_seconds = None
            assistant_entry = None
            resp_completed = None
            error_seen = None
            phase = "start"
            deadline = time.monotonic() + args.timeout
            while time.monotonic() < deadline:
                try:
                    raw = ws.recv(timeout=0.5)
                except TimeoutError:
                    continue
                msg = json.loads(raw)
                typ = msg.get("type")
                p = msg.get("payload") or {}
                if typ not in ("session.state", "audio.capture.ready", "transcript.partial"):
                    rec["events"].append(typ)
                if typ == "error":
                    error_seen = p
                    break
                if typ == "audio.capture.ready" and phase == "start":
                    ready_at = time.perf_counter()
                    phase = "recording"
                    if prompt["wav"]:
                        if winsound is None:
                            error_seen = {"code": "no_winsound", "message": "winsound unavailable for WAV prompt playback"}
                            break
                        prompt_seconds = wav_seconds(Path(prompt["wav"]))
                        winsound.PlaySound(prompt["wav"], winsound.SND_FILENAME)
                        time.sleep(0.35)
                    else:
                        print(f"TURN {idx} READY — speak now ({args.hold:.1f}s)", flush=True)
                        if winsound is not None:
                            try:
                                winsound.Beep(880, 200)
                            except Exception:
                                pass
                        time.sleep(args.hold)
                    ws.send(make_message("ptt.stop"))
                    stop_at = time.perf_counter()
                    phase = "stopping"
                elif typ == "transcript.final":
                    rec["user_transcript"] = p.get("text")
                elif typ == "response.completed":
                    resp_completed = p
                    completed_at = time.perf_counter()
                    phase = "waiting"
                elif typ == "conversation.entry" and p.get("role") == "assistant":
                    assistant_entry = p
                elif typ == "session.state" and p.get("state") == "IDLE" and phase in ("stopping", "waiting") and resp_completed is not None:
                    idle_at = time.perf_counter()
                    break
            if error_seen is not None:
                errors.append({"turn": idx, "error": error_seen})
                rec["error"] = error_seen
            if idle_at is None and error_seen is None:
                errors.append({"turn": idx, "error": "timeout", "last_events": rec["events"][-12:]})
                rec["error"] = "timeout"
            metrics = (resp_completed or {}).get("metrics") or {}
            rec.update({
                "ready_ms": round((ready_at - t0) * 1000, 1) if ready_at else None,
                "prompt_seconds": round(prompt_seconds, 3) if prompt_seconds is not None else None,
                "turn_ms_after_stop": round((idle_at - stop_at) * 1000, 1) if (idle_at and stop_at) else None,
                "capture_seconds": metrics.get("capture_seconds"),
                "playback_seconds": metrics.get("playback_seconds"),
                "timing": metrics.get("timing"),
                "simulated": (resp_completed or {}).get("simulated"),
                "assistant_text": (assistant_entry or {}).get("text"),
                "provider_metadata": metrics.get("provider_metadata"),
                "event_types": sorted(set(rec["events"])),
            })
            turns.append(rec)
            print(
                "TURN", idx, "capture", rec["capture_seconds"], "playback", rec["playback_seconds"],
                "simulated", rec["simulated"], "text_len", len(rec["assistant_text"] or ""),
                "error", bool(rec.get("error")), flush=True,
            )
            time.sleep(0.2)

        # Stop the session cleanly so the next test gets a fresh Qwen context.
        try:
            ws.send(make_message("session.stop", {}))
            stop_deadline = time.monotonic() + 15
            while time.monotonic() < stop_deadline:
                try:
                    msg = json.loads(ws.recv(timeout=0.5))
                except TimeoutError:
                    continue
                if msg.get("type") in ("session.stopped", "error"):
                    break
        except Exception:
            pass

    result = {
        "started_at": started_at,
        "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "url": args.url,
        "provider": args.provider,
        "session_id": session_id,
        "mode": "tts_playback" if (args.wav or args.manifest) else "manual_speech",
        "turns_requested": len(prompts),
        "turns_completed": len(turns),
        "turns": turns,
        "errors": errors,
        "note": "Prompt text is the known synthetic/manual test phrase; user_transcript is filled only if the real provider emitted transcript.final.",
        "manual_quality_review_required": True,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("SUMMARY", json.dumps({
        "turns_completed": len(turns),
        "turns_requested": len(prompts),
        "errors": len(errors),
        "mode": result["mode"],
        "out": str(out),
        "session_id": session_id,
    }, ensure_ascii=False), flush=True)
    return 0 if (len(turns) == len(prompts) and not errors) else 1


if __name__ == "__main__":
    raise SystemExit(main())
