import struct

import pytest

from app.config import Settings
from app.core.audio_router import AudioFrameError, AudioRouter, CHUNK_BYTES, MAX_FRAME_BYTES


def frame(seq: int, payload: bytes) -> bytes:
    return struct.pack(">I", seq) + payload


def test_capture_sequence_and_reset():
    router = AudioRouter(Settings(max_capture_seconds=2))
    router.begin_capture("stream-1")
    seq, pcm = router.accept_capture_frame(frame(0, b"\x01\x00" * 480))
    assert (seq, len(pcm)) == (0, 960)
    seq, pcm = router.accept_capture_frame(frame(1, b"\x01\x00" * 480))
    assert seq == 1
    with pytest.raises(AudioFrameError, match="sequence mismatch"):
        router.accept_capture_frame(frame(3, b"\x00\x00"))
    router.end_capture()
    with pytest.raises(AudioFrameError, match="no active capture"):
        router.accept_capture_frame(frame(0, b"\x00\x00"))


def test_rejects_bad_frames():
    router = AudioRouter(Settings())
    router.begin_capture("s")
    with pytest.raises(AudioFrameError, match="too short"):
        router.accept_capture_frame(b"\x00\x00")
    with pytest.raises(AudioFrameError, match="empty"):
        router.accept_capture_frame(frame(0, b""))
    with pytest.raises(AudioFrameError, match="16-bit"):
        router.accept_capture_frame(frame(0, b"\x00"))
    with pytest.raises(AudioFrameError, match="too large"):
        router.accept_capture_frame(frame(0, b"\x00" * (MAX_FRAME_BYTES + 2)))
    with pytest.raises(AudioFrameError, match="sequence mismatch"):
        router.accept_capture_frame(frame(1, b"\x00\x00"))
    small = AudioRouter(Settings(max_capture_seconds=0))
    small.begin_capture("s2")
    with pytest.raises(AudioFrameError, match="exceed"):
        small.accept_capture_frame(frame(0, b"\x00\x00"))


def test_playback_frame_header():
    router = AudioRouter(Settings())
    payload = bytes(960)
    out = router.make_playback_frame(7, payload)
    assert len(out) == 964
    assert struct.unpack(">I", out[:4])[0] == 7
    assert out[4:] == payload
    with pytest.raises(AudioFrameError):
        router.make_playback_frame(0, b"\x00")
    with pytest.raises(AudioFrameError):
        router.make_playback_frame(0, b"")


def test_debug_capture_is_opt_in_and_cleaned(tmp_path):
    settings = Settings(debug_record_audio=False, debug_audio_dir=tmp_path)
    router = AudioRouter(settings)
    router.begin_capture("s")
    router.accept_capture_frame(frame(0, b"\x01\x00" * 10))
    router.end_capture()
    assert list(tmp_path.glob("*.pcm")) == []

    settings = Settings(debug_record_audio=True, debug_audio_dir=tmp_path)
    router = AudioRouter(settings)
    router.begin_capture("s")
    router.accept_capture_frame(frame(0, b"\x01\x00" * 10))
    router.end_capture()
    files = list(tmp_path.glob("capture_*.pcm"))
    assert len(files) == 1
    assert files[0].read_bytes() == b"\x01\x00" * 10
