"""Hold PTT for N seconds (used to test device cleanup when the WebSocket drops)."""
import argparse
import json
import time
import uuid
import sys
from websockets.sync.client import connect


def msg(type_, payload=None):
    return json.dumps({"version": 1, "type": type_, "message_id": uuid.uuid4().hex,
                       "timestamp": int(time.time() * 1000), "payload": payload or {}})


ap = argparse.ArgumentParser()
ap.add_argument("--hold", type=float, default=20.0)
args = ap.parse_args()
with connect("ws://127.0.0.1:8000/ws/ui", open_timeout=5) as ws:
    ws.recv(timeout=5)
    ws.send(msg("ptt.start"))
    deadline = time.monotonic() + 10
    ready = False
    while time.monotonic() < deadline:
        try:
            m = json.loads(ws.recv(timeout=0.5))
        except TimeoutError:
            continue
        if m.get("type") == "audio.capture.ready":
            ready = True
            break
    print("READY" if ready else "NOT_READY", flush=True)
    if ready:
        try:
            time.sleep(args.hold)
            ws.send(msg("ptt.stop"))
            print("RELEASED", flush=True)
        except Exception as exc:
            print("HOLD_INTERRUPTED", type(exc).__name__, flush=True)
