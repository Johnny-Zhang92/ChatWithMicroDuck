"""Device-side unit tests (standard library unittest; run on the Microduck).

    cd device && python3 -m unittest discover -s tests -v
"""
import math
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from audio_bridge.audio_processor import (  # noqa: E402
    CAPTURE_RATE,
    TARGET_RATE,
    AudioQualityMeter,
    Decimator,
    PcmStreamProcessor,
    design_lowpass_taps,
    extract_channel,
    frequency_response_db,
)


def tone(freq, seconds, rate=CAPTURE_RATE, amp=10000.0):
    n = int(rate * seconds)
    return [int(round(amp * math.sin(2 * math.pi * freq * i / rate))) for i in range(n)]


def rms(samples):
    if not samples:
        return 0.0
    return math.sqrt(sum(float(x) * x for x in samples) / len(samples))


class LowpassTests(unittest.TestCase):
    def test_frequency_response(self):
        taps = design_lowpass_taps()
        self.assertEqual(len(taps), 95)
        self.assertAlmostEqual(sum(taps), 1.0, places=6)
        # passband (voice)
        self.assertGreater(frequency_response_db(taps, 1000, CAPTURE_RATE), -0.5)
        self.assertGreater(frequency_response_db(taps, 8000, CAPTURE_RATE), -0.5)
        # stopband: everything above the 12 kHz Nyquist of the 24 kHz stream
        for f in (12000, 15000, 18000, 22000):
            db = frequency_response_db(taps, f, CAPTURE_RATE)
            self.assertLess(db, -50.0, f"{f} Hz attenuation only {db:.1f} dB")

    def test_decimator_preserves_in_band_tone(self):
        d = Decimator()
        out = d.process(tone(1000, 0.5))
        self.assertEqual(len(out), int(TARGET_RATE * 0.5))
        expected_rms = 10000.0 / math.sqrt(2)
        self.assertGreater(rms(out[200:]), expected_rms * 0.9)
        self.assertLess(rms(out[200:]), expected_rms * 1.1)

    def test_decimator_suppresses_alias_tone(self):
        # 15 kHz would alias to 9 kHz if decimated without anti-aliasing.
        d = Decimator()
        out = d.process(tone(15000, 0.5))
        self.assertLess(rms(out[200:]), 100.0)  # >40 dB below a 10k amplitude tone (7071 rms)

    def test_streaming_matches_single_block(self):
        signal = tone(1000, 0.1) + tone(3000, 0.1)
        whole = Decimator().process(signal)
        d = Decimator()
        parts = []
        for i in range(0, len(signal), 480):
            parts.extend(d.process(signal[i:i + 480]))
        self.assertEqual(whole, parts)


class ChannelTests(unittest.TestCase):
    def test_extract_right_channel(self):
        frames = [(100, -100), (200, -200), (300, -300)]
        pcm = b"".join(struct.pack("<hh", l, r) for l, r in frames)
        self.assertEqual(extract_channel(pcm, 2, 1), [-100, -200, -300])
        self.assertEqual(extract_channel(pcm, 2, 0), [100, 200, 300])
        with self.assertRaises(ValueError):
            extract_channel(b"\x00\x00\x00", 2, 1)

    def test_processor_uses_only_right_channel(self):
        frames = []
        for i in range(960):
            right = int(round(10000 * math.sin(2 * math.pi * 1000 * i / 48000)))
            frames.append((12345 if i % 2 else -12345, right))  # loud junk on the left
        pcm = b"".join(struct.pack("<hh", l, r) for l, r in frames)
        proc = PcmStreamProcessor()
        out = proc.process(pcm)
        self.assertEqual(len(out), 960)  # 480 samples * 2 bytes
        samples = list(struct.unpack("<480h", out))
        # right channel 1 kHz tone survives; left-channel +/-12345 alternation would
        # otherwise appear as a 24 kHz square wave and survive decimation wildly
        # differently. Check by feeding a pure-left signal and expecting silence.
        left_only = b"".join(struct.pack("<hh", 20000 if i % 2 else -20000, 0) for i in range(960))
        out2 = PcmStreamProcessor().process(left_only)
        self.assertEqual(out2, bytes(960))

    def test_processor_output_size(self):
        proc = PcmStreamProcessor()
        pcm = b"\x01\x00" * 2 * 960
        out = proc.process(pcm)
        self.assertEqual(len(out), 960)

    def test_invalid_frame_length(self):
        proc = PcmStreamProcessor()
        with self.assertRaises(ValueError):
            proc.process(b"\x00\x00\x00")


class QualityMeterTests(unittest.TestCase):
    def test_quality_metrics(self):
        meter = AudioQualityMeter()
        frame = struct.pack("<480h", *([16384] * 480))
        meter.feed(frame)
        snap = meter.snapshot()
        self.assertEqual(snap["samples"], 480)
        self.assertEqual(snap["clipped_samples"], 0)
        self.assertAlmostEqual(snap["peak_dbfs"], -6.02, places=1)
        self.assertAlmostEqual(snap["rms_dbfs"], -6.02, places=1)
        # first 100 ms window = 2400 samples; feed 6 x 20 ms frames
        meter = AudioQualityMeter()
        for _ in range(6):
            meter.feed(struct.pack("<480h", *([0] * 480)))
        meter.feed(struct.pack("<480h", *([32000] * 480)))
        snap = meter.snapshot()
        self.assertEqual(snap["first_100ms_peak_dbfs"], -120.0)
        self.assertGreater(snap["peak_dbfs"], -1.0)

    def test_clipping_count(self):
        meter = AudioQualityMeter()
        meter.feed(struct.pack("<4h", 32767, -32768, 100, -100))
        snap = meter.snapshot()
        self.assertEqual(snap["clipped_samples"], 2)


if __name__ == "__main__":
    unittest.main()
