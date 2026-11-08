"""Optional Arabic OCR on protected pixels; text is evidence, not instructions."""

import hashlib
import json
import re
import unicodedata
from importlib.metadata import version
from pathlib import Path

import numpy as np
from PIL import ImageOps

from .providers import ProviderError
from .schemas import OcrRegion

OCR_REVISION = 'ppocrv5-ar-c1192e63-det-4d97c44a-words3'
TRANSLATION_REVISION = 'c5b2a50db78d6be98ae207223f8d4f63bc7a0ff1'
ARABIC_SCORE = 0.80  # Engine score, not a probability of a correct reading.


def has_arabic(text):
    return any('ARABIC' in unicodedata.name(c, '') and unicodedata.category(c).startswith('L') for c in text)


def bounds(box):
    points = np.asarray(box, dtype=float)
    return (float(points[:, 0].min()), float(points[:, 1].min()),
            float(points[:, 0].max()), float(points[:, 1].max()))


def group_bounds(group):
    return bounds(np.concatenate(group))


def line_groups(boxes):
    """Group detector words into nearby rows without losing their own boxes."""
    groups = []
    for box in list(boxes)[:60]:
        x, y, r, b = bounds(box)
        if r <= x or b <= y or not np.isfinite([x, y, r, b]).all():
            continue
        groups.append([np.asarray(box, dtype=float)])
    changed = True
    while changed:
        changed = False
        for i, first in enumerate(groups):
            a = group_bounds(first)
            for j in range(i + 1, len(groups)):
                b = group_bounds(groups[j])
                overlap = min(a[3], b[3]) - max(a[1], b[1])
                heights = (a[3] - a[1], b[3] - b[1])
                gap = max(0, max(a[0], b[0]) - min(a[2], b[2]))
                if overlap >= 0.5 * min(heights) and gap <= 1.5 * max(heights):
                    groups[i].extend(groups.pop(j))
                    changed = True
                    break
            if changed:
                break
    return sorted(groups, key=lambda g: (group_bounds(g)[1], -group_bounds(g)[2]))[:30]


def line_boxes(boxes):
    return [group_bounds(group) for group in line_groups(boxes)]


def overlaps(a, b):
    a, b = bounds(a), bounds(b)
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area = min((a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1]))
    return area > 0 and intersection / area > 0.5


def merge_evidence(latin, arabic, uncertain_boxes=()):
    blocked = [a.box for a in arabic] + list(uncertain_boxes)
    retained = [r for r in latin if not any(overlaps(r.box, box) for box in blocked)]
    return sorted(retained + arabic, key=lambda r: (bounds(r.box)[1], bounds(r.box)[0]))[:30]


def translation_is_usable(source, text, language='en'):
    if not text.strip() or has_arabic(text):
        return False

    def numbers(value):
        value = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)
        return sorted(re.findall(r'\d+', value))

    if numbers(source) != numbers(text):
        return False
    folded = ''.join(c for c in unicodedata.normalize('NFKD', source) if not unicodedata.combining(c))
    if re.search(r'\b(?:ممنوع|محظور|لا)\b', folded):
        pattern = r'\b(?:no|not|never|prohibited|forbidden|unauthorized|ban|banned)\b' if language == 'en' else r"\b(?:non|pas|interdit\w*|defendu\w*|défendu\w*|aucun\w*)\b|n[’']"
        if not re.search(pattern, text, re.I):
            return False
    return True


class ArabicReader:
    def __init__(self, model_cache):
        import onnxruntime
        onnxruntime.disable_telemetry_events()
        try:
            from rapidocr import LangDet, LangRec, OCRVersion, RapidOCR
        except ImportError as exc:
            raise ProviderError('Arabic OCR dependencies unavailable. Install requirements-arabic.txt.') from exc
        if version('rapidocr') != '3.10.0':
            raise ProviderError('Arabic OCR requires rapidocr 3.10.0. Install requirements-arabic.txt.')
        pins = json.loads((Path(__file__).parents[1] / 'model-revisions.json').read_text())['arabic-ocr']
        paths = {}
        for name, pin in pins.items():
            path = Path(model_cache) / 'arabic-ocr' / (name + '.onnx')
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != pin['sha256']:
                raise ProviderError('Arabic OCR model missing or changed. Run scripts/download_models.py --only arabic-ocr ar-en.')
            paths[name] = str(path.resolve())
        self.engine = RapidOCR(params={
            'Det.ocr_version': OCRVersion.PPOCRV5, 'Det.lang_type': LangDet.MULTI,
            'Det.model_path': paths['detector'], 'Rec.ocr_version': OCRVersion.PPOCRV5,
            'Rec.lang_type': LangRec.ARABIC, 'Rec.model_path': paths['recognizer'],
            'Global.use_cls': False, 'Global.log_level': 'error',
            'EngineConfig.onnxruntime.intra_op_num_threads': 2,
            'EngineConfig.onnxruntime.inter_op_num_threads': 1,
        })

    def _agreed(self, first_image, second_image):
        first = self.engine(first_image, use_det=False, use_rec=True, use_cls=False)
        second = self.engine(second_image, use_det=False, use_rec=True, use_cls=False)
        text = unicodedata.normalize('NFKC', first.txts[0]).strip() if first.txts else ''
        other = unicodedata.normalize('NFKC', second.txts[0]).strip() if second.txts else ''
        score = float(first.scores[0]) if first.txts else 0
        other_score = float(second.scores[0]) if second.txts else 0
        valid = (bool(text) and np.isfinite([score, other_score]).all()
                 and min(score, other_score) >= ARABIC_SCORE and len(text) <= 500
                 and re.sub(r'\s+', '', text) == re.sub(r'\s+', '', other))
        return (text, min(score, other_score)) if valid else None, has_arabic(text) or has_arabic(other)

    def _word_readings(self, image, group, context=False):
        values = []
        for box in sorted(group, key=lambda value: -bounds(value)[2]):
            x, y, r, b = bounds(box)
            left, top = max(0, int(x)), max(0, int(y))
            right, bottom = min(image.width, int(r)+1), min(image.height, int(b)+1)
            if right <= left or bottom <= top:
                values.append((None, box))
                continue
            crop = image.crop((left, top, right, bottom))
            border = max(2, round(min(crop.size) * 0.04))
            if context:
                first = image.crop((max(0, int(x)-6), max(0, int(y)-4),
                                    min(image.width, int(r)+7), min(image.height, int(b)+5)))
                second = image.crop((max(0, int(x)-12), max(0, int(y)-8),
                                     min(image.width, int(r)+13), min(image.height, int(b)+9)))
                reading, _ = self._agreed(first, second)
                box = [[max(0, x-6), max(0, y-4)], [min(image.width, r+7), max(0, y-4)],
                       [min(image.width, r+7), min(image.height, b+5)], [max(0, x-6), min(image.height, b+5)]]
            else:
                reading, _ = self._agreed(crop, ImageOps.expand(crop, border=border, fill='white'))
            values.append((reading, box))
        return values

    @staticmethod
    def _join_words(values):
        pieces = []
        for text in values:
            # Adjacent detector boxes can both contain the same punctuation.
            if pieces and pieces[-1][-1:] in ('،', ',', ';', '؛'):
                text = text.lstrip(pieces[-1][-1]).lstrip()
            if text:
                pieces.append(text)
        return ' '.join(pieces)

    def read(self, image):
        self.uncertain_boxes = []
        found = self.engine(image, use_det=True, use_rec=False, use_cls=False)
        if found.boxes is None:
            return []
        evidence = []
        for group in line_groups(found.boxes):
            x, y, r, b = group_bounds(group)
            if min(image.width, int(r)+7) <= max(0, int(x)-6) or min(image.height, int(b)+5) <= max(0, int(y)-4):
                continue
            row_box = [[x, y], [r, y], [r, b], [x, b]]
            reading, arabic = self._agreed(
                image.crop((max(0, int(x)-6), max(0, int(y)-4),
                            min(image.width, int(r)+7), min(image.height, int(b)+5))),
                image.crop((max(0, int(x)-12), max(0, int(y)-8),
                            min(image.width, int(r)+13), min(image.height, int(b)+9))))
            word_values = None
            if reading is None and arabic and len(group) >= 3 and r-x > 6*(b-y):
                # A long line may lose letters when squeezed into the recognizer.
                # Accept it only when EVERY detected word independently agrees in
                # tight and padded views. Never drop an unstable word or digit.
                word_values = self._word_readings(image, group)
                if all(value is not None for value, _ in word_values):
                    text = self._join_words([value[0] for value, _ in word_values])
                    if has_arabic(text) and len(text) <= 500:
                        reading = text, min(value[1] for value, _ in word_values)
            if reading is None or not has_arabic(reading[0]):
                if arabic:
                    self.uncertain_boxes.append(row_box)
                continue
            text, score = reading
            if len(group) > 1:
                word_values = word_values or self._word_readings(image, group, context=True)
                # Locate only the words actually verified by the whole-line
                # reading. This keeps a neighboring English word outside its
                # Arabic evidence box instead of erasing that Latin OCR region.
                selected = [(value, box) for value, box in word_values
                            if value and value[0] in text]
                if (selected and self._join_words([value[0] for value, _ in selected]) == text):
                    x, y, r, b = group_bounds([box for _, box in selected])
                    row_box = [[x, y], [r, y], [r, b], [x, b]]
                    score = min(score, *(value[1] for value, _ in selected))
            evidence.append(OcrRegion(text=text, score=score, box=row_box,
                                      engine='rapidocr-arabic', engine_version='3.10.0',
                                      model_revision=OCR_REVISION))
        return evidence
