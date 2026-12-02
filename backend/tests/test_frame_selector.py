import cv2
import numpy as np

from app.privacy import FrameSelector


def doorway(label="EXIT", panel_color=(50, 85, 130)):
    image = np.full((360, 480, 3), 190, dtype=np.uint8)
    cv2.rectangle(image, (114, 12), (350, 350), (50, 50, 50), 7)
    cv2.rectangle(image, (119, 17), (345, 345), panel_color, -1)
    cv2.rectangle(image, (175, 91), (273, 130), (235, 235, 235), -1)
    cv2.putText(image, label, (179, 119), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (15, 15, 15), 2, cv2.LINE_AA)
    cv2.line(image, (306, 196), (332, 196), (220, 220, 220), 5)
    return image


def moved(image, dx, dy, angle=0, brightness=0, scale=1):
    height, width = image.shape[:2]
    warp = cv2.getRotationMatrix2D((width / 2, height / 2), angle, scale)
    warp[:, 2] += [dx, dy]
    aligned = cv2.warpAffine(image, warp, (width, height), borderMode=cv2.BORDER_REPLICATE)
    return cv2.addWeighted(aligned, 1, aligned, 0, brightness)


def accepts(selector, frame):
    ok, jpeg = cv2.imencode(".jpg", frame)
    assert ok
    return selector.accept(jpeg.tobytes())[0]


def test_ten_seconds_of_handheld_jitter_then_a_new_view(monkeypatch):
    now = 100.0
    monkeypatch.setattr("app.privacy.time.monotonic", lambda: now)
    selector = FrameSelector()
    door = doorway()
    assert accepts(selector, door)
    assert not accepts(selector, np.zeros_like(door))
    for seconds, dx, dy, angle, brightness in [(2, 6, -3, 0.6, 4), (6, -8, 4, -1.2, -3), (10, 7, 5, 1.4, 6)]:
        now = 100.0 + seconds
        assert not accepts(selector, moved(door, dx, dy, angle, brightness, scale=1.015))

    now += 1
    new_view = np.full_like(door, 240)
    cv2.putText(new_view, "BUS STOP", (45, 200), cv2.FONT_HERSHEY_SIMPLEX, 2.7, (20, 20, 20), 6)
    assert accepts(selector, new_view)
    assert not accepts(selector, moved(new_view, 3, -2))
    assert accepts(selector, door)  # Returning to the door is a new observation.


def test_legible_label_change_on_otherwise_identical_door():
    selector = FrameSelector()
    assert accepts(selector, doorway("A12"))
    assert accepts(selector, moved(doorway("A13"), 6, 2, 0.5, scale=1.012))


def test_detects_color_change_at_similar_brightness():
    selector = FrameSelector()
    # The two BGR colors have nearly identical grayscale intensity.
    assert accepts(selector, doorway(panel_color=(20, 65, 170)))
    assert accepts(selector, doorway(panel_color=(140, 100, 55)))


def test_gradual_pan_is_compared_with_last_accepted_view():
    selector = FrameSelector()
    door = doorway()
    assert accepts(selector, door)
    assert not accepts(selector, moved(door, 6, 0))
    assert not accepts(selector, moved(door, 12, 0))
    assert accepts(selector, moved(door, 30, 0))
