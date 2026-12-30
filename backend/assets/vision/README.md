# Face detector asset

`face_detection_yunet_2026may.onnx` is the dynamic-input YuNet face detector
from the [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet).
It is used only by the safe `look_at_person` tool to locate an already-visible
face in a single camera snapshot.

- Source file: `models/face_detection_yunet/face_detection_yunet_2026may.onnx`
- Model card and citation: [`models/face_detection_yunet/README.md`](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/README.md)
- License: MIT (the model directory's `LICENSE` applies)
- Input: one PNG frame from the robot's existing mediad `/frame` endpoint,
  decoded in memory and never written to disk or logged
- Output: face boxes, confidence and landmarks only; no embeddings, names, or
  identity data

The backend stores the model under its source path.  OpenCV 5.x on Windows
cannot reliably open model files whose absolute path contains non-ASCII
characters, so `app/core/vision.py` copies the weights once to an ASCII temp
path if necessary.  Only model weights are copied there, never camera frames.
