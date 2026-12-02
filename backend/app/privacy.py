"""Redact in memory before persistence, model inference or dashboard output."""

import io
import threading
import time
from dataclasses import dataclass

import numpy as np
from PIL import Image


class PrivacyError(Exception):
    pass


@dataclass(frozen=True)
class RedactedFrame:
    jpeg: bytes
    faces: int


class FaceRedactor:
    def __init__(self, model_cache):
        self.path = model_cache / "face_detection_yunet.onnx"
        self._detector = None
        self._lock = threading.Lock()

    def apply(self, data: bytes) -> RedactedFrame:
        import cv2

        if not self.path.is_file():
            raise PrivacyError("Privacy model missing. Run scripts/download_models.py before capturing.")
        try:
            with self._lock:
                image = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))[:, :, ::-1].copy()
                h, w = image.shape[:2]
                if self._detector is None:
                    self._detector = cv2.FaceDetectorYN.create(str(self.path), "", (w, h), 0.6, 0.3, 5000)
                self._detector.setInputSize((w, h))
                _, faces = self._detector.detect(image)
                for face in [] if faces is None else faces:
                    x, y, fw, fh = face[:4]
                    x0, y0 = max(0, int(x - fw * 0.25)), max(0, int(y - fh * 0.3))
                    x1, y1 = min(w, int(x + fw * 1.25)), min(h, int(y + fh * 1.3))
                    # Cover a generous region; a small blur can preserve identifying detail.
                    image[y0:y1, x0:x1] = 32
                ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if not ok:
                    raise ValueError("Encoding failed")
                return RedactedFrame(encoded.tobytes(), 0 if faces is None else len(faces))
        except Exception as exc:
            raise PrivacyError("Privacy processing failed. Frame discarded; capture is blocked.") from exc


class FrameSelector:
    def __init__(self):
        self.previous = None
        self.last_accepted = 0.0

    @staticmethod
    def _similar_pixels(previous, current, overlap=None):
        import cv2

        # Allow a modest, uniform exposure change across the whole view. Keep
        # channel differences so a new object of a different color still counts.
        delta = current.astype(np.int16) - previous
        exposure = np.mean(delta if overlap is None else delta[overlap])
        difference = np.abs(delta - int(np.clip(exposure, -18, 18))).max(axis=2).astype(np.float32)
        if overlap is not None:
            difference[~overlap] = 0
        if difference.mean() >= 5:
            return False
        # A changed label or a small object can be lost in the whole-frame mean.
        return cv2.blur(difference, (9, 9)).max() < 16

    @classmethod
    def _same_view(cls, previous, current):
        import cv2

        if previous.shape != current.shape:
            return False
        if cls._similar_pixels(previous, current):
            return True
        height, width = current.shape[:2]
        if min(height, width) < 16:
            return False
        # Fit small shifts, tilts and scale changes relative to the last saved
        # frame. If registration fails, keep the candidate for analysis.
        try:
            score, transform = cv2.findTransformECC(
                cv2.cvtColor(previous, cv2.COLOR_RGB2GRAY), cv2.cvtColor(current, cv2.COLOR_RGB2GRAY),
                np.eye(2, 3, dtype=np.float32), cv2.MOTION_AFFINE,
                (cv2.TERM_CRITERIA_COUNT | cv2.TERM_CRITERIA_EPS, 30, 0.0001),
            )
        except cv2.error:
            return False
        if not np.isfinite(score) or score < 0.90 or not np.isfinite(transform).all():
            return False
        size = np.array([width, height])
        linear_delta = transform[:, :2] - np.eye(2)
        center_shift = linear_delta @ (size / 2) + transform[:, 2]
        # Bound both the movement of the center and the deformation of the
        # surrounding image. A deliberate pan or closer view can add information.
        if np.any(np.abs(center_shift) > 0.05 * size) or np.linalg.norm(linear_delta, ord=2) > 0.06:
            return False
        # Warp the alpha channel too so padding never counts as scene content.
        rgba = cv2.cvtColor(current, cv2.COLOR_RGB2RGBA)
        aligned = cv2.warpAffine(rgba, transform, (width, height), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        return cls._similar_pixels(previous, aligned[:, :, :3], aligned[:, :, 3] == 255)

    def accept(self, redacted: bytes) -> tuple[bool, str]:
        import cv2

        with Image.open(io.BytesIO(redacted)) as image:
            gray = np.asarray(image.convert("L"))
            if float(gray.mean()) < 22:
                return False, "Too dark; point the camera toward better lighting."
            if float(cv2.Laplacian(gray, cv2.CV_64F).var()) < 18:
                return False, "Image is blurry; hold the camera steady."
            image.thumbnail((320, 320), Image.Resampling.BILINEAR)
            small = cv2.GaussianBlur(np.asarray(image.convert("RGB")), (5, 5), 1)
        now = time.monotonic()
        if (
            self.previous is not None
            and now - self.last_accepted < 60
            and self._same_view(self.previous, small)
        ):
            return False, "Scene unchanged; no duplicate stored."
        self.previous = small
        self.last_accepted = now
        return True, "Selected a useful frame."
