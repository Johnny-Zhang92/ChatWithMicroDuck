"""Streaming PCM16 mono resampler for the Qwen-Audio-Realtime input path.

The Microduck Audio Bridge sends 24 kHz mono S16_LE PCM (20 ms / 960 bytes
frames).  Qwen-Audio-Realtime's ``input_audio_format="pcm"`` format is
documented as 16 kHz, 16-bit, mono; its output is 24 kHz, 16-bit, mono.

This module performs a rational 3/2 decimation with a windowed-sinc FIR
anti-alias filter.  It is a pure-stdlib polyphase implementation: zero-stuffing
the input by 2 to an internal 48 kHz rate, low-pass filtering with cutoff
7.2 kHz, and keeping every third sample (48 kHz -> 16 kHz).  Output samples are
evaluated directly from input samples using the two polyphase branches, so no
intermediate 48 kHz buffer is allocated.

For a 20 ms input frame (480 input samples) the output is exactly 320 samples
(640 bytes), preserving duration.  The filter has Hamming-windowed taps and
strong attenuation at/above the 8 kHz output Nyquist limit.
"""
from __future__ import annotations

import math
import sys
from array import array

INPUT_RATE = 24000
OUTPUT_RATE = 16000
INPUT_CHANNELS = 1
OUTPUT_CHANNELS = 1
SAMPLE_WIDTH_BYTES = 2
SAMPLE_WIDTH_BITS = 16
DEFAULT_TAPS = 191
DEFAULT_CUTOFF_HZ = 7200.0
INTERMEDIATE_RATE = 48000
BIG_ENDIAN_HOST = sys.byteorder != "little"


def _design_branches(taps: int, cutoff_hz: float) -> tuple[list[float], list[float]]:
    """Design the two polyphase branches of a Hamming-windowed sinc filter.

    The impulse response is designed at the internal 48 kHz rate so the
    intermediate low-pass suppresses content above the 16 kHz output Nyquist
    before decimation.  Each branch is normalised to DC gain 1.0 so a constant
    input produces a constant output regardless of the output phase.
    """
    if taps < 16 or taps % 2 == 0:
        raise ValueError("taps must be an odd integer >= 16")
    if not (0.0 < cutoff_hz < OUTPUT_RATE / 2):
        raise ValueError("cutoff_hz must be between 0 and 8000 Hz")
    fc = cutoff_hz / INTERMEDIATE_RATE
    center = (taps - 1) / 2.0
    prototype: list[float] = []
    for k in range(taps):
        n = k - center
        if abs(n) < 1e-12:
            sinc = 2.0 * fc
        else:
            sinc = math.sin(2.0 * math.pi * fc * n) / (math.pi * n)
        window = 0.54 - 0.46 * math.cos(2.0 * math.pi * k / (taps - 1))
        prototype.append(sinc * window)
    branches: list[list[float]] = []
    for parity in (0, 1):
        branch = [prototype[k] for k in range(parity, taps, 2)]
        dc = sum(branch)
        if abs(dc) < 1e-12:
            raise ValueError("degenerate resampler filter")
        branches.append([v / dc for v in branch])
    return branches[0], branches[1]


class Pcm24kTo16kResampler:
    """Stateful 24 kHz -> 16 kHz mono S16_LE resampler.

    Feed 24 kHz PCM chunks with :meth:`feed`; it returns the corresponding
    16 kHz PCM bytes for all output samples that are now determined.  There is
    no look-ahead: output ``m`` depends only on input samples up to
    ``floor(3*m/2)``, so no separate flush/tail buffering is required.  Call
    :meth:`reset` before each independent PTT utterance.
    """

    def __init__(
        self,
        *,
        taps: int = DEFAULT_TAPS,
        cutoff_hz: float = DEFAULT_CUTOFF_HZ,
    ) -> None:
        self._branches = _design_branches(taps, cutoff_hz)
        self._taps = taps
        self._cutoff_hz = cutoff_hz
        self._input: array = array("h")
        self._next_output_index = 0

    @property
    def taps(self) -> int:
        return self._taps

    @property
    def cutoff_hz(self) -> float:
        return self._cutoff_hz

    def reset(self) -> None:
        self._input = array("h")
        self._next_output_index = 0

    def feed(self, pcm: bytes) -> bytes:
        """Consume 24 kHz S16_LE mono PCM and return newly available 16 kHz PCM."""
        if not pcm:
            return b""
        if len(pcm) % SAMPLE_WIDTH_BYTES != 0:
            raise ValueError("PCM input must contain an integer number of 16-bit samples")
        incoming = array("h")
        incoming.frombytes(pcm)
        if BIG_ENDIAN_HOST:
            incoming.byteswap()
        self._input.extend(incoming)
        total_input = len(self._input)
        output = array("h")
        m = self._next_output_index
        even = self._branches[0]
        odd = self._branches[1]
        while True:
            parity = m & 1
            branch = odd if parity else even
            base = (3 * m - parity) // 2
            if base >= total_input:
                break
            limit = len(branch) - 1
            if base < limit:
                limit = base
            acc = 0.0
            x = self._input
            for t in range(limit + 1):
                acc += branch[t] * x[base - t]
            value = int(round(acc))
            if value > 32767:
                value = 32767
            elif value < -32768:
                value = -32768
            output.append(value)
            m += 1
        self._next_output_index = m
        if BIG_ENDIAN_HOST:
            output.byteswap()
        return output.tobytes()
