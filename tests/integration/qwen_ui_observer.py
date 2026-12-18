#!/usr/bin/env python
"""Passive /ws/ui observer for a human-driven Qwen PTT session.

Connect while the human uses the Web Console in their own browser.  This client
never sends commands; it only records the server broadcasts (with local receive
timestamps) to JSONL so per-turn metrics/answers can be reconstructed after the
session.  Stop it with Ctrl-C or by stopping the managed background job.

Usage:
  python tests/integration/qwen_ui_observer.py --out logs/qwen_voice_observer.jsonl
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from websockets.sync.client import connect


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:8000/ws/ui")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "logs" / "qwen_voice_observer.jsonl"))
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f, connect(args.url, open_timeout=5, max_size=8 * 1024 * 1024) as ws:
        def write(kind: str, obj) -> None:
            rec = {
                "local_time": datetime.now(timezone.utc).astimezone().isoformat(timespec="milliseconds"),
                "kind": kind,
                "obj": obj,
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
        write("observer_connected", {"url": args.url})
        print("observer connected; recording to", out, flush=True)
        for raw in ws:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                write("non_json", {"length": len(raw)})
                continue
            write("message", msg)
        write("observer_disconnected", {})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
