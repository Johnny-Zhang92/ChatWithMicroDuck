"""Automated UI-protocol client for M1 end-to-end tests.

It connects to /ws/ui exactly like the Web Console, holds the PTT button
(ptt.start -> wait RECORDING -> hold -> ptt.stop) and waits until the device
has played the provider audio and the session returns to IDLE.

Usage:
  python m1_ui_client_test.py [--url ws://127.0.0.1:8000/ws/ui] [--turns 1] [--hold 0.8]
  (run with system Python or backend venv; needs the `websockets` package)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from datetime import datetime

from websockets.sync.client import connect


def make_message(type_, payload=None):
    return json.dumps({
        "version": 1,
        "type": type_,
        "message_id": uuid.uuid4().hex,
        "timestamp": int(time.time() * 1000),
        "payload": payload or {},
    }, ensure_ascii=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:8000/ws/ui")
    ap.add_argument("--turns", type=int, default=1)
    ap.add_argument("--hold", type=float, default=0.8)
    ap.add_argument("--timeout", type=float, default=30.0)
    args = ap.parse_args()

    started_at = datetime.now().isoformat(timespec="seconds")
    turns = []
    errors = []
    with connect(args.url, open_timeout=5, max_size=4 * 1024 * 1024) as ws:
        welcome = json.loads(ws.recv(timeout=5))
        print("WELCOME", welcome.get("type"), "device_online=",
              welcome.get("payload", {}).get("device", {}).get("online"), flush=True)
        for turn in range(1, args.turns + 1):
            t0 = time.perf_counter()
            ws.send(make_message("ptt.start"))
            rec = {"turn": turn, "events": []}
            ready_at = stop_at = completed_at = idle_at = None
            state = "IDLE"
            resp_completed = None
            assistant_entry = None
            deadline = time.monotonic() + args.timeout
            phase = "start"
            while time.monotonic() < deadline:
                try:
                    raw = ws.recv(timeout=0.5)
                except TimeoutError:
                    continue
                msg = json.loads(raw)
                typ = msg.get("type")
                p = msg.get("payload") or {}
                rec["events"].append(typ)
                if typ == "error":
                    errors.append({"turn": turn, "error": p})
                    print("ERROR", p, flush=True)
                    break
                if typ == "audio.capture.ready" and phase == "start":
                    ready_at = time.perf_counter()
                    phase = "recording"
                    # hold then release
                    time.sleep(args.hold)
                    ws.send(make_message("ptt.stop"))
                    stop_at = time.perf_counter()
                    phase = "stopping"
                elif typ == "session.state":
                    state = p.get("state")
                    if state == "RECORDING" and ready_at is None:
                        # audio.capture.ready may arrive just before/after; treat as ready only if event seen
                        pass
                    if state == "IDLE" and phase in ("stopping", "waiting") and resp_completed is not None:
                        idle_at = time.perf_counter()
                        break
                elif typ == "response.completed":
                    resp_completed = p
                    completed_at = time.perf_counter()
                    phase = "waiting"
                elif typ == "conversation.entry" and p.get("role") == "assistant":
                    assistant_entry = p
            if idle_at is None:
                errors.append({"turn": turn, "error": "timeout", "last_events": rec["events"][-12:]})
                print("TIMEOUT turn", turn, rec["events"][-12:], flush=True)
                break
            metrics = (resp_completed or {}).get("metrics") or {}
            entry = {
                "turn": turn,
                "ready_ms": round((ready_at - t0) * 1000, 1) if ready_at else None,
                "turn_ms": round((idle_at - stop_at) * 1000, 1) if stop_at else None,
                "capture_seconds": metrics.get("capture_seconds"),
                "playback_seconds": metrics.get("playback_seconds"),
                "timing": metrics.get("timing"),
                "simulated": (resp_completed or {}).get("simulated"),
                "text": (assistant_entry or {}).get("text"),
                "event_types": sorted(set(rec["events"])),
            }
            turns.append(entry)
            print("TURN", json.dumps({k: v for k, v in entry.items() if k not in ("text", "event_types")}, ensure_ascii=False), flush=True)
            time.sleep(0.2)

        # leave the conversation session running for the next test; final report includes errors
    summary = {
        "started_at": started_at,
        "url": args.url,
        "turns_requested": args.turns,
        "turns_completed": len(turns),
        "hold_s": args.hold,
        "turns": turns,
        "errors": errors,
    }
    print("SUMMARY " + json.dumps(summary, ensure_ascii=False), flush=True)
    return 0 if (len(turns) == args.turns and not errors) else 1


if __name__ == "__main__":
    sys.exit(main())
