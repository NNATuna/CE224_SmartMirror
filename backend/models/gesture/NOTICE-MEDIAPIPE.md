# MediaPipe palm + hand landmarks (OpenCV Zoo ONNX)

Source: https://github.com/opencv/opencv_zoo
Pinned commit: `48b10fa505aeb51fbd127fc60a5c660040e823b7`.

The two unmodified FP32 ONNX files are converted MediaPipe models distributed
by the OpenCV project under Apache-2.0. See `LICENSE-MEDIAPIPE` and upstream:

- https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/palm_detection_mediapipe
- https://github.com/opencv/opencv_zoo/tree/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/handpose_estimation_mediapipe

| File | Bytes | SHA-256 (matches upstream Git LFS object ID) |
| --- | ---: | --- |
| `palm_detection_mediapipe_2023feb.onnx` | 3905734 | `78ff51c38496b7fc8b8ebdb6cc8c1abb02fa6c38427c6848254cdaba57fcce7c` |
| `handpose_estimation_mediapipe_2023feb.onnx` | 4099621 | `db0898ae717b76b075d9bf563af315b29562e11f8df5027a1ef07b02bef6d81c` |

Palm input: RGB float32 NHWC `[1,192,192,3]`, values `[0,1]`, letterboxed
without distorting aspect ratio. Hand landmark input: rotated/cropped RGB
float32 NHWC `[1,224,224,3]`. Both run on ONNX Runtime CPU, with configured
`PHOTO_GESTURE_THREADS` (default one).

`backend/services/mediapipe_onnx_models.py` adapts OpenCV Zoo's `mp_palmdet.py`
and `mp_handpose.py`: inference uses ONNX Runtime, the equivalent 2016 anchor
centers are generated instead of storing a large literal table, and NMS receives
xywh boxes as required by OpenCV. Rotation and landmark inverse mapping follow
upstream. Full-hand boxes shown by our adapter are the extrema of the 21 joints,
without upstream's decorative enlargement.

The confidence shown is **hand presence**, the minimum of the palm and landmark
model scores. `Open_Palm` is our geometric rule on five extended fingers, using
3D joint angles and wrist distances. It is **not** the score of Google's canned
Gesture Recognizer classifier. Other detected hands remain visible in the test
viewer but cannot confirm photo actions. Up to two hands are evaluated per frame.

Photo confirmation uses a minimum hand-presence confidence of 0.60. Thumb
MCP/IP angles must be at least 125/140 degrees; other fingers' PIP/DIP angles
must be at least 145/140 degrees, with fingertips farther from the wrist than
their PIP by a factor of 1.05. All five fingers must pass. The stable-frame and
three-second hold safeguards remain enabled.

This deployment does not install the MediaPipe Python SDK or TensorFlow. The
Tasks SDK versions tried on this Pi were terminated with SIGKILL during native
model initialization; the ONNX alternative was verified with actual inference.
The existing NumPy, Pillow, OpenCV headless and ONNX Runtime environment is used.
