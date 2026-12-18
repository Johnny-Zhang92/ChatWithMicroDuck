"""Analyze a PCM WAV: format, RMS, peak, clipping, silence, per-channel stats.
Read-only; prints a JSON object plus a short human summary.
"""
import json
import sys
import wave
import numpy as np

path = sys.argv[1]
with wave.open(path, "rb") as w:
    ch = w.getnchannels()
    width = w.getsampwidth()
    rate = w.getframerate()
    frames = w.getnframes()
    comp = w.getcomptype()
    raw = w.readframes(frames)

dtype = {1: np.int8, 2: "<i2", 3: "u1", 4: "<i4"}[width]
data = np.frombuffer(raw, dtype=dtype)
if width == 3:  # 24-bit: reconstruct signed int32
    b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
    data = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) |
            (b[:, 2].astype(np.int32) << 16))
    data = np.where(data >= 1 << 23, data - (1 << 24), data)
data = data.astype(np.float64)
maxval = float(2 ** (8 * width - 1))
if width == 3:
    maxval = float(2 ** 23)
norm = data / maxval
if ch > 0:
    norm = norm.reshape(-1, ch)

def db(x):
    return float(20 * np.log10(max(x, 1e-12)))

out = {
    "file": path,
    "sample_rate": rate,
    "bit_depth": 8 * width,
    "channels": ch,
    "frames": frames,
    "duration_s": round(frames / rate, 3),
    "compression": comp,
    "max_possible": maxval,
}
per = {}
for c in range(ch):
    x = norm[:, c]
    rms = float(np.sqrt(np.mean(x ** 2)))
    peak = float(np.max(np.abs(x)))
    clip = int(np.sum(np.abs(data.reshape(-1, ch)[:, c]) >= maxval - 1))
    # 20ms frame RMS timeline
    fl = max(1, int(rate * 0.02))
    n = len(x) // fl
    if n:
        fr = np.sqrt(np.mean(x[: n * fl].reshape(n, fl) ** 2, axis=1))
        silent_frames = int(np.sum(fr < 10 ** (-60 / 20)))
        # longest continuous silence
        longest = cur = 0
        for s in (fr < 10 ** (-60 / 20)):
            cur = cur + 1 if s else 0
            longest = max(longest, cur)
        per[c] = {
            "rms_dbfs": round(db(rms), 2),
            "peak_dbfs": round(db(peak), 2),
            "peak_raw": int(np.max(np.abs(data.reshape(-1, ch)[:, c]))),
            "clipped_samples": clip,
            "silence_fraction_below_-60dBFS": round(silent_frames / n, 3),
            "longest_silence_s": round(longest * 0.02, 2),
            "dc_offset": round(float(np.mean(x)), 6),
            "has_signal": bool(rms > 10 ** (-50 / 20)),
        }
    else:
        per[c] = {"rms_dbfs": round(db(rms), 2), "peak_dbfs": round(db(peak), 2)}
out["channels_detail"] = per
if ch == 2:
    a, b = norm[:, 0], norm[:, 1]
    denom = float(np.sqrt(np.sum(a * a) * np.sum(b * b)))
    out["channel_correlation"] = round(float(np.sum(a * b) / denom), 4) if denom else None
    # which channel carries more energy
    out["louder_channel_index"] = int(np.argmax([per[c]["rms_dbfs"] for c in range(ch)]))
# 1-second timeline (max of channels)
sec = rate
timeline = []
for i in range(0, len(norm), sec):
    seg = norm[i:i + sec]
    timeline.append(round(db(float(np.sqrt(np.mean(seg ** 2)))), 1))
out["rms_dbfs_per_second"] = timeline
print(json.dumps(out, ensure_ascii=False, indent=2))
