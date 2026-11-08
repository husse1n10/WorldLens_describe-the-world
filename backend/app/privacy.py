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

    def accept(self, redacted: bytes) -> tuple[bool, str]:
        import cv2

        gray = np.asarray(Image.open(io.BytesIO(redacted)).convert("L"))
        if float(gray.mean()) < 22:
            return False, "Too dark; point the camera toward better lighting."
        if float(cv2.Laplacian(gray, cv2.CV_64F).var()) < 18:
            return False, "Image is blurry; hold the camera steady."
        small = cv2.resize(gray, (32, 32)).astype(np.float32)
        now = time.monotonic()
        if (
            self.previous is not None
            and now - self.last_accepted < 60
            and float(np.abs(small - self.previous).mean()) < 5
        ):
            return False, "Scene unchanged; no duplicate stored."
        self.previous = small
        self.last_accepted = now
        return True, "Selected a useful frame."
