"""Measure the actual 24 kHz -> 16 kHz resampler used by QwenRealtimeProvider.

Writes JSON with frame/duration checks, steady-state passband and alias
attenuation, and a high-level-input clipping check.  Run with the backend venv.
"""
from __future__ import annotations

import json
import math
import struct
import time
from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.providers.audio_resampler import Pcm24kTo16kResampler  # noqa: E402

IN_RATE = 24000


def tone(freq: int, seconds: float, amplitude: int = 12000) -> bytes:
    n = int(IN_RATE * seconds)
    return struct.pack(
        f"<{n}h",
        *[int(round(amplitude * math.sin(2 * math.pi * freq * i / IN_RATE))) for i in range(n)],
    )


def run(pcm: bytes) -> bytes:
    r = Pcm24kTo16kResampler()
    out = bytearray()
    for i in range(0, len(pcm), 960):
        out.extend(r.feed(pcm[i:i + 960]))
    return bytes(out)


def gain_db(source: bytes, out: bytes, skip: int = 800) -> float:
    src = struct.unpack(f"<{len(source)//2}h", source)
    dst = struct.unpack(f"<{len(out)//2}h", out)
    mid = dst[skip:-skip] if len(dst) > 2 * skip else dst
    sr = math.sqrt(sum(v * v for v in src) / len(src))
    dr = math.sqrt(sum(v * v for v in mid) / len(mid))
    return round(20 * math.log10(max(dr, 1e-12) / sr), 2)


def main() -> int:
    r = Pcm24kTo16kResampler()
    frame_out = r.feed(struct.pack("<480h", *([0] * 480)))
    one_sec_in = tone(1000, 1.0)
    t0 = time.perf_counter()
    one_sec_out = run(one_sec_in)
    elapsed = time.perf_counter() - t0
    tones = {}
    for f in (1000, 6000, 7000, 7500, 8000, 9000, 11000):
        src = tone(f, 0.5)
        dst = run(src)
        tones[str(f)] = {
            "gain_db_steady_state": gain_db(src, dst),
            "output_seconds": round(len(dst) / 2 / 16000, 3),
        }
    high = run(tone(1000, 0.25, amplitude=30000))
    high_samples = struct.unpack(f"<{len(high)//2}h", high)
    result = {
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "input": {"rate": 24000, "channels": 1, "bit_depth": 16, "format": "pcm16le"},
        "output": {"rate": 16000, "channels": 1, "bit_depth": 16, "format": "pcm16le"},
        "algorithm": "polyphase windowed-sinc FIR (Hamming), 3/2 decimation",
        "taps": r.taps,
        "cutoff_hz": r.cutoff_hz,
        "frame_480_samples_out_bytes": len(frame_out),
        "one_second_input_samples": 24000,
        "one_second_output_samples": len(one_sec_out) // 2,
        "one_second_output_seconds": round(len(one_sec_out) / 2 / 16000, 3),
        "processing_seconds_per_1s_audio": round(elapsed, 3),
        "gain_db_steady_state_boundaries_excluded": tones,
        "high_level_input_no_clipping": {
            "input_amplitude": 30000,
            "output_peak": max(high_samples),
            "output_min": min(high_samples),
            "clipped_samples_at_int16_bounds": sum(
                1 for v in high_samples if v >= 32767 or v <= -32768
            ),
        },
        "note": "gain is 20*log10(output RMS / input RMS), steady-state middle of 0.5 s tones; boundaries excluded to remove filter startup transient",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
