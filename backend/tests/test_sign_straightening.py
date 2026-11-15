import cv2
import numpy as np
from PIL import Image

from app.schemas import OcrRegion
from app.sign_straightening import read_with_straightening, straighten_sign


def photo(corners):
    pixels = np.full((480, 640, 3), 175, dtype=np.uint8)
    cv2.fillConvexPoly(pixels, np.array(corners, dtype=np.int32), (32, 72, 54))
    return Image.fromarray(pixels)


def region(text, box, score=0.85):
    return OcrRegion(text=text, box=box, score=score, engine_version="test")


def test_only_a_complete_tilted_boundary_is_corrected():
    tilted = photo([[94, 75], [553, 155], [515, 382], [107, 423]])
    correction = straighten_sign(tilted)
    assert correction is not None
    width, height = correction.image.size
    rectangle = np.array([[[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]]], np.float32)
    np.testing.assert_allclose(cv2.perspectiveTransform(rectangle, correction.inverse)[0], correction.corners, atol=0.02)
    assert straighten_sign(photo([[95, 100], [555, 100], [555, 390], [95, 390]])) is None
    assert straighten_sign(photo([[0, 75], [553, 155], [515, 382], [0, 423]])) is None
    assert straighten_sign(Image.new("RGB", (640, 480), "white")) is None


def test_corrected_text_maps_back_to_original_and_keeps_outside_text():
    source = photo([[94, 75], [553, 155], [515, 382], [107, 423]])
    outside = region("OFFICE", [[10, 10], [79, 10], [79, 25], [10, 25]])
    uncertain = region("ROOM", [[230, 230], [310, 244], [310, 268], [230, 254]], 0.69)
    corrected = region("ROOM B", [[115, 90], [220, 90], [220, 120], [115, 120]], 0.93)
    result, transform = read_with_straightening(source, lambda image: [outside, uncertain] if image is source else [corrected])
    assert transform is not None
    assert result[0] == outside
    assert [line.text for line in result] == ["OFFICE", "ROOM B"]
    inverse = np.array(transform.inverse).reshape(3, 3)
    expected = cv2.perspectiveTransform(np.array([corrected.box], np.float32), inverse)[0]
    np.testing.assert_allclose(result[1].box, expected, atol=0.02)


def test_a_confident_original_reading_wins_when_correction_disagrees():
    source = photo([[94, 75], [553, 155], [515, 382], [107, 423]])
    line = region("ROOM B", [[230, 230], [340, 244], [340, 268], [230, 254]], 0.95)
    other = region("ROOM D", [[115, 90], [220, 90], [220, 120], [115, 120]], 0.99)
    original = [line]
    result, transform = read_with_straightening(source, lambda image: original if image is source else [other])
    assert result is original
    assert transform is None


def test_an_agreeing_corrected_read_keeps_the_original_word_spacing():
    source = photo([[94, 75], [553, 155], [515, 382], [107, 423]])
    line = region("ROOM B", [[230, 230], [340, 244], [340, 268], [230, 254]])
    corrected = region("ROOMB", [[115, 90], [220, 90], [220, 120], [115, 120]])
    result, transform = read_with_straightening(source, lambda image: [line] if image is source else [corrected])
    assert transform is not None
    assert result[0].text == "ROOM B"


def test_an_ocr_error_on_the_corrected_crop_preserves_the_original():
    source = photo([[94, 75], [553, 155], [515, 382], [107, 423]])
    original = [region("ROOM B", [[230, 230], [340, 244], [340, 268], [230, 254]])]

    def read(image):
        if image is source:
            return original
        raise RuntimeError("OCR could not read the corrected image")

    result, transform = read_with_straightening(source, read)
    assert result is original
    assert transform is None
