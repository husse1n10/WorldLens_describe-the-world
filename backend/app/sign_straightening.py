"""Perspective correction for a clearly bounded sign in a protected photo."""

import re
from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from .schemas import OcrRectification, OcrRegion

ROOM_LABEL = re.compile(r"(room|salle)\s+([A-Z0-9]{1,6})", re.I)
_ROOM_RETRY = re.compile(r"(room|salle)([A-Z]|[A-Z]?\d[A-Z0-9]{0,4})?", re.I)


def recover_room_labels(
    image: Image.Image, original: list[OcrRegion], read_line: Callable[[Image.Image], tuple[str, float] | None],
) -> list[OcrRegion]:
    recovered = list(original)
    for index, current in enumerate(original):
        prefix = _ROOM_RETRY.fullmatch(current.text)
        if not prefix:
            continue
        corners = np.asarray(current.box)
        x0, y0 = corners.min(axis=0)
        x1, y1 = corners.max(axis=0)
        height = y1 - y0
        top_edge = corners[1] - corners[0]
        # Tilted lines get another opportunity on the straightened image.
        if height < 12 or top_edge[0] <= 0 or abs(top_edge[1]) > 0.12 * top_edge[0]:
            continue
        left, top = max(0, int(x0 - 0.25 * height)), max(0, int(y0 - 0.20 * height))
        right, bottom = min(image.width, int(x1 + 1.65 * height)), min(image.height, int(y1 + 0.20 * height))
        if right <= left or bottom <= top:
            continue
        if not prefix[2]:
            # Require visible contrast beyond the original detector box before extending a bare word.
            start = int(x1)
            if right <= start:
                continue
            strip = np.asarray(image.crop((start, top, right, bottom)).convert("L"))
            low, high = np.percentile(strip, [5, 95])
            if high - low < 30:
                continue
        try:
            result = read_line(image.crop((left, top, right, bottom)))
        except (cv2.error, OSError, RuntimeError, ValueError):
            continue
        if not result:
            continue
        text, score = result
        label = ROOM_LABEL.fullmatch(text)
        if not label or not 0.75 <= score <= 1 or label[1].casefold() != prefix[1].casefold():
            continue
        if prefix[2] and label[2].casefold() != prefix[2].casefold():
            continue
        box = current.box if prefix[2] else [[left, top], [right, top], [right, bottom], [left, bottom]]
        recovered[index] = current.model_copy(update={"text": text, "score": score, "box": box})
    return recovered


@dataclass
class StraightenedSign:
    image: Image.Image
    corners: np.ndarray
    inverse: np.ndarray


def _sign_corners(image: Image.Image) -> np.ndarray | None:
    sample = image.copy()
    sample.thumbnail((720, 720), Image.Resampling.LANCZOS)
    width, height = sample.size
    if min(width, height) < 64:
        return None

    gray = np.asarray(sample.convert("L"))
    edges = cv2.Canny(cv2.GaussianBlur(gray, (5, 5), 0), 35, 110)
    edges = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(contour)
        if area < width * height * 0.08:
            break
        if area > width * height * 0.88:
            continue
        polygon = cv2.approxPolyDP(contour, cv2.arcLength(contour, True) * 0.024, True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        if abs(cv2.contourArea(polygon) / area - 1) > 0.12:
            continue
        points = polygon.reshape(4, 2).astype(np.float32)
        margin = min(width, height) * 0.015
        if np.any(points < margin) or np.any(points > np.array([width, height]) - margin):
            continue
        center = points.mean(axis=0)
        angles = np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0])
        points = points[np.argsort(angles)]
        points = np.roll(points, -int(np.argmin(points.sum(axis=1))), axis=0)
        vectors = np.roll(points, -1, axis=0) - points
        sides = np.linalg.norm(vectors, axis=1)
        top, right, bottom, left = sides
        aspect = max(top, bottom) / max(right, left)
        if sides.min() < 26 or not 0.33 <= aspect <= 5.5:
            continue
        if min(top, bottom) / max(top, bottom) < 0.30 or min(left, right) / max(left, right) < 0.30:
            continue
        # Avoid remapping a front-facing sign and repeating its OCR.
        skew = max(abs(top - bottom) / max(top, bottom), abs(left - right) / max(left, right))
        tilt = max(abs(vectors[0, 1]) / top, abs(vectors[2, 1]) / bottom,
                   abs(vectors[1, 0]) / right, abs(vectors[3, 0]) / left)
        if max(skew, tilt) < 0.08:
            return None
        points *= np.array([image.width / width, image.height / height], dtype=np.float32)
        return points
    return None


def straighten_sign(image: Image.Image) -> StraightenedSign | None:
    corners = _sign_corners(image)
    if corners is None:
        return None
    top, right, bottom, left = np.linalg.norm(np.roll(corners, -1, axis=0) - corners, axis=1)
    width, height = max(top, bottom), max(left, right)
    scale = min(1, 1280 / max(width, height))
    width, height = round(float(width * scale)), round(float(height * scale))
    if min(width, height) < 32:
        return None
    rectangle = np.array([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], dtype=np.float32)
    transform = cv2.getPerspectiveTransform(corners, rectangle)
    invertible, inverse = cv2.invert(transform)
    if not invertible or not np.isfinite(inverse).all():
        return None
    pixels = cv2.warpPerspective(np.asarray(image), transform, (width, height), flags=cv2.INTER_LINEAR)
    return StraightenedSign(Image.fromarray(pixels), corners, inverse)


def _text_key(text: str) -> str:
    return "".join(character for character in text.casefold() if character.isalnum())


def _prefer_corrected(original: list[OcrRegion], corrected: list[OcrRegion]) -> bool:
    before = [(_text_key(line.text), line.score) for line in original]
    after = [(_text_key(line.text), line.score) for line in corrected]
    chars = sum(len(text) for text, _ in after)
    if chars < 2:
        return False
    if [text for text, _ in before] == [text for text, _ in after]:
        return True
    joined = "".join(text for text, _ in after)
    if any(text and score >= 0.9 and text not in joined for text, score in before):
        return False
    before_score = sum(len(text) * score for text, score in before)
    after_score = sum(len(text) * score for text, score in after)
    return after_score / chars >= 0.74 and after_score > before_score * 1.08


def read_with_straightening(
    image: Image.Image, read: Callable[[Image.Image], list[OcrRegion]],
) -> tuple[list[OcrRegion], OcrRectification | None]:
    original = read(image)
    try:
        sign = straighten_sign(image)
    except cv2.error:
        return original, None
    if sign is None:
        return original, None

    inside = []
    for index, region in enumerate(original):
        center = np.asarray(region.box).mean(axis=0)
        if cv2.pointPolygonTest(sign.corners, tuple(map(float, center)), False) >= 0:
            inside.append(index)
    before = [original[index] for index in inside]
    try:
        corrected = read(sign.image)[:30 - (len(original) - len(inside))]
    except (cv2.error, OSError, RuntimeError, ValueError):
        return original, None
    if not _prefer_corrected(before, corrected):
        return original, None
    points = cv2.perspectiveTransform(np.asarray([line.box for line in corrected], dtype=np.float32), sign.inverse)
    if not np.isfinite(points).all():
        return original, None
    points = np.clip(points, [0, 0], [image.width, image.height])
    same_lines = [_text_key(line.text) for line in before] == [_text_key(line.text) for line in corrected]
    mapped = []
    for index, (line, box) in enumerate(zip(corrected, points, strict=True)):
        text = line.text
        if same_lines and not ROOM_LABEL.fullmatch(text):
            text = before[index].text
        mapped.append(line.model_copy(update={"box": box.tolist(), "text": text}))
    # Preserve original OCR outside the sign and insert the corrected lines in reading order.
    first = inside[0] if inside else len(original)
    replaced = set(inside)
    result = original[:first] + mapped + [line for index, line in enumerate(original[first:], first) if index not in replaced]
    metadata = OcrRectification(width=sign.image.width, height=sign.image.height, inverse=sign.inverse.ravel().tolist())
    return result, metadata
