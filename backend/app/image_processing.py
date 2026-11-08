"""Bounded, non-generative enhancement of already face-covered pixels.

The retained source is unchanged. OCR uses that source; only visual inference
uses the enhanced copy in RAM. These operations cannot recover hidden detail.
"""

from dataclasses import dataclass

import numpy as np
from PIL import Image

PROFILE = 'contrast-unsharp-v1'


@dataclass
class PreparedImage:
    image: Image.Image
    metadata: dict
    issues: list[str]


def prepare_image(image, enabled=True):
    import cv2

    rgb = np.asarray(image.convert('RGB')).copy()
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    brightness = float(gray.mean())
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    low, high = np.percentile(gray, [5, 95])
    issues = (['dark'] if brightness < 45 else []) + (['blurred'] if sharpness < 18 else [])
    steps = []
    # Flat black/white and nearly featureless inputs are not "repaired".
    if enabled and high - low >= 12 and high > 15:
        lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
        luminance = lab[:, :, 0]
        if brightness < 70:
            table = np.rint(255 * (np.arange(256, dtype=np.float32) / 255) ** 0.75).astype(np.uint8)
            luminance = cv2.LUT(luminance, table)
            steps.append('gamma')
        if high - low < 100:
            contrast = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8)).apply(luminance)
            luminance = cv2.addWeighted(luminance, 0.65, contrast, 0.35, 0)
            steps.append('local_contrast')
        lab[:, :, 0] = luminance
        if steps:
            rgb = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)
        # Mild edge sharpening, not a claim of deblurring or restored text.
        if 3 <= sharpness < 70:
            blurred = cv2.GaussianBlur(rgb, (0, 0), 0.8)
            rgb = cv2.addWeighted(rgb, 1.2, blurred, -0.2, 0)
            steps.append('unsharp')
    result = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    return PreparedImage(Image.fromarray(rgb), {
        'profile': PROFILE if enabled else 'original', 'steps': steps,
        'brightness_before': round(brightness, 3),
        'brightness_after': round(float(result.mean()), 3),
        'sharpness_before': round(sharpness, 3),
        'sharpness_after': round(float(cv2.Laplacian(result, cv2.CV_64F).var()), 3),
        'source_unchanged': True,
    }, issues)
