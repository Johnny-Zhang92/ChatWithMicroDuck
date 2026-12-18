"""Audio DSP for the Microduck Audio Bridge (standard library only).

M0 findings:
  * AIC3104 capture is 2 channels at 48 kHz; only the right channel carries the
    onboard microphone signal (left channel is all zeros).
  * Transport format is 24 kHz / mono / S16_LE.
  * The first 300 ms after opening the microphone contains a power-up transient
    and is discarded in audio_capture.py.

The 48 kHz -> 24 kHz conversion uses a windowed-sinc low-pass FIR followed by
decimation (anti-aliasing), not naive sample dropping.
"""
from __future__ import annotations

import math
from array import array
from operator import mul
from typing import Iterable, Sequence

TARGET_RATE = 24000
CAPTURE_RATE = 48000


def _sinc(x: float) -> float:
    if abs(x) < 1e-12:
        return 1.0
    return math.sin(math.pi * x) / (math.pi * x)


def design_lowpass_taps(
    fs_in: int = CAPTURE_RATE,
    fs_out: int = TARGET_RATE,
    num_taps: int = 95,
    cutoff_ratio: float = 0.90,
) -> tuple[float, ...]:
    """Hamming-windowed sinc low-pass, DC gain normalised to 1.0.

    cutoff_ratio is relative to the output Nyquist (fs_out/2). 0.90 gives a
    passband edge around 10.8 kHz for 48k -> 24k and a stopband that covers
    the 12-24 kHz alias region.
    """
    if num_taps % 2 == 0:
        num_taps += 1
    cutoff_hz = (fs_out / 2.0) * cutoff_ratio
    fc = cutoff_hz / fs_in  # cycles per input sample
    mid = (num_taps - 1) / 2.0
    taps: list[float] = []
    for n in range(num_taps):
        window = 0.54 - 0.46 * math.cos(2.0 * math.pi * n / (num_taps - 1))
        taps.append(2.0 * fc * _sinc(2.0 * fc * (n - mid)) * window)
    gain = sum(taps)
    return tuple(t / gain for t in taps)


def frequency_response_db(taps: Sequence[float], freq_hz: float, fs_in: int) -> float:
    """Magnitude response in dB at freq_hz for unit-sum taps."""
    n = len(taps)
    real = 0.0
    imag = 0.0
    w = 2.0 * math.pi * freq_hz / fs_in
    for k, h in enumerate(taps):
        real += h * math.cos(-w * k)
        imag += h * math.sin(-w * k)
    mag = math.hypot(real, imag)
    return 20.0 * math.log10(max(mag, 1e-15))


class Decimator:
    """Streaming FIR low-pass + integer-factor decimation."""

    def __init__(
        self,
        fs_in: int = CAPTURE_RATE,
        fs_out: int = TARGET_RATE,
        num_taps: int = 95,
        cutoff_ratio: float = 0.90,
    ) -> None:
        if fs_in % fs_out != 0:
            raise ValueError("fs_in must be an integer multiple of fs_out")
        if fs_out <= 0 or fs_in <= 0:
            raise ValueError("invalid sample rates")
        self.fs_in = fs_in
        self.fs_out = fs_out
        self.factor = fs_in // fs_out
        self.taps = design_lowpass_taps(fs_in, fs_out, num_taps, cutoff_ratio)
        self._history: list[int] = [0] * (len(self.taps) - 1)
        self._index = 0  # global index of the next input sample

    def reset(self) -> None:
        self._history = [0] * (len(self.taps) - 1)
        self._index = 0

    def process(self, samples: Iterable[int]) -> list[int]:
        data = list(samples)
        if not data:
            return []
        taps = self.taps
        n_taps = len(taps)
        history_len = n_taps - 1
        buf = self._history + data
        base = history_len
        start = (-self._index) % self.factor
        out: list[int] = []
        for i in range(start, len(data), self.factor):
            g = base + i
            # window ending at the current input sample; reverse() pairs h[k] with x[n-k]
            window = buf[g - history_len : g + 1]
            acc = sum(map(mul, taps, reversed(window)))
            value = int(round(acc))
            if value > 32767:
                value = 32767
            elif value < -32768:
                value = -32768
            out.append(value)
        self._history = buf[-history_len:] if history_len else []
        self._index += len(data)
        return out


def extract_channel(pcm: bytes, channels: int, channel_index: int) -> list[int]:
    """Interleaved little-endian S16_LE PCM -> one channel as int samples."""
    if channels < 1 or not (0 <= channel_index < channels):
        raise ValueError("invalid channel selection")
    frame_bytes = channels * 2
    if len(pcm) % frame_bytes != 0:
        raise ValueError("PCM byte length is not a whole number of frames")
    samples = array("h")
    samples.frombytes(pcm)
    if len(samples) == 0:
        return []
    return list(samples[channel_index::channels])


class PcmStreamProcessor:
    """48 kHz stereo S16_LE (right channel) -> 24 kHz mono S16_LE."""

    def __init__(
        self,
        channels: int = 2,
        channel_index: int = 1,
        fs_in: int = CAPTURE_RATE,
        fs_out: int = TARGET_RATE,
        num_taps: int = 95,
    ) -> None:
        self.channels = channels
        self.channel_index = channel_index
        self.decimator = Decimator(fs_in, fs_out, num_taps)

    @property
    def input_frame_bytes(self) -> int:
        return self.channels * 2

    def process(self, pcm: bytes) -> bytes:
        if len(pcm) % self.input_frame_bytes != 0:
            raise ValueError("input PCM is not aligned to whole frames")
        right = extract_channel(pcm, self.channels, self.channel_index)
        mono = self.decimator.process(right)
        out = array("h")
        out.extend(mono)
        return out.tobytes()

    def reset(self) -> None:
        self.decimator.reset()


def _dbfs_rms(mean_square: float) -> float:
    if mean_square <= 0:
        return -120.0
    return round(10.0 * math.log10(mean_square / (32768.0 * 32768.0)), 2)


def _dbfs_peak(peak: int) -> float:
    if peak <= 0:
        return -120.0
    return round(20.0 * math.log10(peak / 32768.0), 2)


class AudioQualityMeter:
    """Measures the 24 kHz mono PCM that is actually sent to the laptop.

    The first-window metrics (100 ms at 24 kHz) let us verify that the capture
    startup transient was discarded before any frame was transmitted.
    """

    def __init__(self, first_window_seconds: float = 0.1, rate: int = TARGET_RATE) -> None:
        self.first_window_samples = int(first_window_seconds * rate)
        self.samples = 0
        self.sum_square = 0
        self.peak = 0
        self.clipped = 0
        self.first_samples = 0
        self.first_sum_square = 0
        self.first_peak = 0

    def feed(self, pcm: bytes) -> None:
        if not pcm:
            return
        arr = array("h")
        arr.frombytes(pcm)
        if not arr:
            return
        sq = sum(x * x for x in arr)
        peak = max(max(arr), -min(arr))
        clipped = sum(1 for x in arr if x >= 32767 or x <= -32768)
        self.samples += len(arr)
        self.sum_square += sq
        if peak > self.peak:
            self.peak = peak
        self.clipped += clipped
        remaining = self.first_window_samples - self.first_samples
        if remaining > 0:
            take = arr[:remaining]
            self.first_samples += len(take)
            self.first_sum_square += sum(x * x for x in take)
            first_peak = max(max(take), -min(take))
            if first_peak > self.first_peak:
                self.first_peak = first_peak

    def snapshot(self) -> dict:
        if self.samples == 0:
            return {"rms_dbfs": None, "peak_dbfs": None, "clipped_samples": 0,
                    "first_100ms_rms_dbfs": None, "first_100ms_peak_dbfs": None,
                    "samples": 0}
        return {
            "rms_dbfs": _dbfs_rms(self.sum_square / self.samples),
            "peak_dbfs": _dbfs_peak(self.peak),
            "clipped_samples": self.clipped,
            "first_100ms_rms_dbfs": (
                _dbfs_rms(self.first_sum_square / self.first_samples) if self.first_samples else None
            ),
            "first_100ms_peak_dbfs": (
                _dbfs_peak(self.first_peak) if self.first_samples else None
            ),
            "samples": self.samples,
        }
