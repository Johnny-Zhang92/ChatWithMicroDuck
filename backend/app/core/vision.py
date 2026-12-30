"""In-view face perception used by the safe ``look_at_person`` skill.

The only camera input is the robot's existing mediad PNG snapshot endpoint.
Frames are processed in memory and are never written to disk or logged.  The
perception result is just face boxes plus their confidence (no identity, no
recognition, no biometric templates).

YuNet (OpenCV Zoo) is used as a small generic face detector.  The OpenCV 5.x
Windows DNN backend can fail to open model files whose path contains non-ASCII
characters, so a non-ASCII model path is copied once to an ASCII temp file;
that temp file contains model weights only, never camera frames.
"""
from __future__ import annotations

import logging
import math
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
YUNET_MODEL_PATH = BACKEND_DIR / "assets" / "vision" / "face_detection_yunet_2026may.onnx"
YUNET_MODEL_NAME = "face_detection_yunet_2026may.onnx"
YUNET_CACHE_NAME = "microduck_face_detection_yunet_2026may.onnx"
MAX_FRAME_BYTES = 8 * 1024 * 1024
# mediad's frame endpoint is returned already rotated to the upright camera
# view.  These thresholds are deliberately conservative and only filter clear
# detections; a small face far away should not cause a big head movement.
FACE_SCORE_THRESHOLD = 0.6


class VisionError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def camera_frame_url(camera_url_override: str, remote_host: str | None) -> str:
    """Return the head-camera PNG URL, or an empty string if unavailable."""
    override = (camera_url_override or "").strip()
    if override:
        return override
    if not remote_host:
        return ""
    host = remote_host.strip()
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:8080/frame"


def fetch_camera_png(url: str, timeout: float = 4.0) -> bytes:
    """Fetch one PNG snapshot over the LAN without using HTTP proxies."""
    if not url:
        raise VisionError("camera_unavailable", "没有可用的摄像头地址")
    request = urllib.request.Request(
        url,
        headers={"Accept": "image/png", "User-Agent": "MicroduckCompanion/1"},
        method="GET",
    )
    # The workspace has proxy variables for cloud APIs; the robot camera is
    # on the local LAN and must never be sent through a proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            status = getattr(response, "status", 200)
            if status != 200:
                raise VisionError("camera_unavailable", f"camera returned HTTP {status}")
            data = response.read(MAX_FRAME_BYTES + 1)
    except VisionError:
        raise
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise VisionError(
            "camera_unavailable", f"camera frame failed: {type(exc).__name__}"
        ) from exc
    if not data:
        raise VisionError("camera_unavailable", "camera returned an empty frame")
    if len(data) > MAX_FRAME_BYTES:
        raise VisionError("camera_frame_too_large", "camera frame is too large")
    return data


def _ascii_model_path(source: Path = YUNET_MODEL_PATH) -> Path:
    if not source.is_file():
        raise VisionError("vision_model_missing", "face detector model is missing")
    if str(source).isascii():
        return source
    cache = Path(tempfile.gettempdir()) / YUNET_CACHE_NAME
    if not str(cache).isascii():
        raise VisionError(
            "vision_model_path",
            "OpenCV cannot open a non-ASCII model path and the temp path is non-ASCII",
        )
    try:
        if not cache.is_file() or cache.stat().st_size != source.stat().st_size:
            staging = cache.with_name(cache.name + f".{os.getpid()}.tmp")
            shutil.copyfile(source, staging)
            os.replace(staging, cache)
    except OSError as exc:
        raise VisionError("vision_model_unreadable", "could not prepare face detector model") from exc
    return cache


class FaceDetector:
    """Thread-safe wrapper around cv2.FaceDetectorYN, created lazily."""

    def __init__(self, model_path: Path = YUNET_MODEL_PATH) -> None:
        self._model_path = model_path
        self._lock = threading.Lock()
        self._detectors: dict[tuple[int, int], Any] = {}
        self._ascii_model: Path | None = None

    def _cv(self) -> tuple[Any, Any]:
        try:
            import cv2  # noqa: PLC0415
            import numpy as np  # noqa: PLC0415
        except Exception as exc:
            raise VisionError(
                "vision_dependency_missing",
                "OpenCV/numpy are not installed in the backend venv",
            ) from exc
        try:
            # OpenCV 5's face detector emits an informational "Targets are not
            # supported by the new graph engine" warning on every first create.
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        except Exception:
            pass
        return cv2, np

    def detect(self, png: bytes) -> dict[str, Any]:
        if not png:
            raise VisionError("invalid_frame", "empty camera frame")
        cv2, np = self._cv()
        image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise VisionError("invalid_frame", "camera frame is not a readable image")
        height, width = image.shape[:2]
        if width < 80 or height < 80:
            raise VisionError("invalid_frame", "camera frame is too small")
        with self._lock:
            detector = self._detectors.get((width, height))
            if detector is None:
                if self._ascii_model is None:
                    self._ascii_model = _ascii_model_path(self._model_path)
                try:
                    detector = cv2.FaceDetectorYN.create(
                        str(self._ascii_model),
                        "",
                        (width, height),
                        FACE_SCORE_THRESHOLD,
                        0.3,
                        5000,
                    )
                except Exception as exc:
                    raise VisionError(
                        "vision_model_error",
                        f"face detector init failed: {type(exc).__name__}",
                    ) from exc
                self._detectors[(width, height)] = detector
            try:
                _retval, raw_faces = detector.detect(image)
            except Exception as exc:
                raise VisionError(
                    "vision_model_error", f"face detector failed: {type(exc).__name__}"
                ) from exc

        faces: list[dict[str, float]] = []
        if raw_faces is not None:
            for row in raw_faces:
                if len(row) < 15:
                    continue
                x, y, w, h = (float(v) for v in row[:4])
                score = float(row[14])
                if not all(math.isfinite(v) for v in (x, y, w, h, score)):
                    continue
                if w <= 0 or h <= 0 or score < FACE_SCORE_THRESHOLD:
                    continue
                left = max(0.0, x)
                top = max(0.0, y)
                right = min(float(width), x + w)
                bottom = min(float(height), y + h)
                if right <= left or bottom <= top:
                    continue
                faces.append({
                    "x": left,
                    "y": top,
                    "w": right - left,
                    "h": bottom - top,
                    "cx": (left + right) / 2.0,
                    "cy": (top + bottom) / 2.0,
                    "score": score,
                })
        return {"width": width, "height": height, "faces": faces}


_DETECTOR: FaceDetector | None = None
_DETECTOR_LOCK = threading.Lock()


def detect_faces_in_png(png: bytes) -> dict[str, Any]:
    """Analyse one in-memory frame; no frame is written or logged."""
    global _DETECTOR
    with _DETECTOR_LOCK:
        if _DETECTOR is None:
            _DETECTOR = FaceDetector()
        detector = _DETECTOR
    return detector.detect(png)


def select_largest_face(faces: list[dict[str, float]]) -> dict[str, float] | None:
    """Pick the largest clear face (closest/most prominent person)."""
    if not faces:
        return None
    return max(faces, key=lambda face: float(face["w"]) * float(face["h"]))


def face_error(face: dict[str, float], width: int, height: int) -> tuple[float, float]:
    """Normalised (+right, +down) image-centre error in [-1, 1]."""
    half_w = max(1.0, width / 2.0)
    half_h = max(1.0, height / 2.0)
    return (
        (float(face["cx"]) - half_w) / half_w,
        (float(face["cy"]) - half_h) / half_h,
    )
