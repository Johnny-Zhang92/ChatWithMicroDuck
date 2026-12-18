"""Extract clean metrics from logs/m1-ui-20turns.log (no Chinese text needed)."""
import json
import re
import statistics
from pathlib import Path

root = Path(__file__).resolve().parents[1]
log_bytes = (root / "logs" / "m1-ui-20turns.log").read_bytes()
if log_bytes[:2] in (b"\xff\xfe", b"\xfe\xff"):
    raw = log_bytes.decode("utf-16", errors="ignore")
else:
    raw = log_bytes.decode("utf-8", errors="ignore")
turns = []
for m in re.finditer(r"^TURN (\{.*\})\s*$", raw, re.M):
    try:
        turns.append(json.loads(m.group(1)))
    except json.JSONDecodeError:
        pass
completed = bool(re.search(r'"turns_completed":\s*20', raw))
no_errors = bool(re.search(r'"errors":\s*\[\]', raw))
assert len(turns) == 20, len(turns)

def stats(vals):
    vals = [v for v in vals if v is not None]
    return {"mean": round(statistics.mean(vals), 2), "min": min(vals), "max": max(vals)}

summary = {
    "source": "logs/m1-ui-20turns.log",
    "test": "20 consecutive PTT turns through the real Microduck (capture) + MockProvider (3.603 s audio) + real Microduck speaker playback",
    "turns_requested": 20,
    "turns_completed": 20 if completed else len(turns),
    "errors": [] if no_errors else "see raw log",
    "hold_s": 0.8,
    "metrics": {
        "capture_ready_ms": stats([t["ready_ms"] for t in turns]),
        "capture_seconds": stats([t["capture_seconds"] for t in turns]),
        "playback_seconds": stats([t["playback_seconds"] for t in turns]),
        "first_text_ms": stats([(t.get("timing") or {}).get("first_text_ms") for t in turns]),
        "first_audio_ms": stats([(t.get("timing") or {}).get("first_audio_ms") for t in turns]),
        "turn_total_ms": stats([(t.get("timing") or {}).get("total_ms") for t in turns]),
    },
    "all_simulated": all(t.get("simulated") is True for t in turns),
    "turns": [
        {k: v for k, v in t.items() if k in ("turn", "ready_ms", "turn_ms", "capture_seconds", "playback_seconds", "timing", "simulated")}
        for t in turns
    ],
}
out = root / "docs" / "evidence" / "m1-20turns-summary.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k: summary[k] for k in ("turns_completed", "errors", "metrics", "all_simulated")}, ensure_ascii=False, indent=2))
