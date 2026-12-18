import math
import struct
from array import array

import pytest

from app.providers.audio_resampler import (
    DEFAULT_CUTOFF_HZ,
    DEFAULT_TAPS,
    INPUT_CHANNELS,
    INPUT_RATE,
    OUTPUT_CHANNELS,
    OUTPUT_RATE,
    Pcm24kTo16kResampler,
)


def _tone(freq_hz: float, seconds: float, amplitude: int = 12000) -> bytes:
    count = int(INPUT_RATE * seconds)
    samples = [
        int(round(amplitude * math.sin(2 * math.pi * freq_hz * i / INPUT_RATE)))
        for i in range(count)
    ]
    return struct.pack(f"<{len(samples)}h", *samples)


def _resample_bytes(pcm: bytes) -> bytes:
    resampler = Pcm24kTo16kResampler()
    out = bytearray()
    for i in range(0, len(pcm), 960):
        out.extend(resampler.feed(pcm[i:i + 960]))
    return bytes(out)


def _decode(pcm: bytes) -> list[int]:
    arr = array("h")
    arr.frombytes(pcm)
    return list(arr)


def _gain_db(pcm_in: bytes, pcm_out: bytes, skip_out: int = 800) -> float:
    source = _decode(pcm_in)
    output = _decode(pcm_out)
    # skip filter startup/end boundary transient; use steady-state middle
    middle = output[skip_out:-skip_out] if len(output) > 2 * skip_out else output
    src_rms = math.sqrt(sum(v * v for v in source) / len(source))
    out_rms = math.sqrt(sum(v * v for v in middle) / len(middle))
    return 20.0 * math.log10(max(out_rms, 1e-12) / src_rms)


def test_resampler_constants():
    assert INPUT_RATE == 24000
    assert OUTPUT_RATE == 16000
    assert INPUT_CHANNELS == 1
    assert OUTPUT_CHANNELS == 1
    r = Pcm24kTo16kResampler()
    assert r.taps == DEFAULT_TAPS
    assert r.cutoff_hz == DEFAULT_CUTOFF_HZ


def test_20ms_frame_yields_640_bytes():
    r = Pcm24kTo16kResampler()
    pcm = struct.pack("<480h", *([0] * 480))
    out = r.feed(pcm)
    assert len(out) == 640  # 320 samples * 2 bytes = 20 ms at 16 kHz


def test_duration_preserved_for_one_second():
    pcm = _tone(1000, 1.0)
    out = _resample_bytes(pcm)
    assert len(_decode(pcm)) == 24000
    assert len(_decode(out)) == 16000
    assert len(out) == 16000 * 2


def test_streaming_matches_single_feed():
    pcm = _tone(1000, 0.3)
    whole = Pcm24kTo16kResampler().feed(pcm)
    chunked = bytearray()
    r = Pcm24kTo16kResampler()
    for i in range(0, len(pcm), 960):
        chunked.extend(r.feed(pcm[i:i + 960]))
    assert bytes(chunked) == whole


def test_reset_clears_state():
    r = Pcm24kTo16kResampler()
    pcm = _tone(1000, 0.05)
    first = r.feed(pcm)
    r.reset()
    second = r.feed(pcm)
    assert first == second


def test_rejects_odd_pcm_and_bad_design_parameters():
    r = Pcm24kTo16kResampler()
    with pytest.raises(ValueError):
        r.feed(b"\x00")
    with pytest.raises(ValueError):
        Pcm24kTo16kResampler(taps=16)
    with pytest.raises(ValueError):
        Pcm24kTo16kResampler(cutoff_hz=8000)


def test_passband_flat_and_output_nyquist_aliasing_suppressed():
    for freq, expected_ok in ((1000, True), (6000, True), (8000, False), (11000, False)):
        source = _tone(freq, 0.5)
        out = _resample_bytes(source)
        gain = _gain_db(source, out)
        if expected_ok:
            assert abs(gain) <= 2.0, (freq, gain)
        else:
            assert gain <= -40.0, (freq, gain)


def test_no_clipping_for_high_level_input():
    source = _tone(1000, 0.25, amplitude=30000)
    output = _decode(_resample_bytes(source))
    assert max(output) < 32767
    assert min(output) > -32768
