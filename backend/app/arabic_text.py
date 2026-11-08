"""Optional Arabic OCR on protected pixels; text is evidence, not instructions."""

import hashlib
import json
import re
import unicodedata
from importlib.metadata import version
from pathlib import Path

import numpy as np

from .providers import ProviderError
from .schemas import OcrRegion

OCR_REVISION = 'ppocrv5-ar-c1192e63-det-4d97c44a-lines2'
TRANSLATION_REVISION = 'c5b2a50db78d6be98ae207223f8d4f63bc7a0ff1'
ARABIC_SCORE = 0.80  # Engine score, not a probability of a correct reading.


def has_arabic(text):
    return any('ARABIC' in unicodedata.name(c, '') and unicodedata.category(c).startswith('L') for c in text)


def bounds(box):
    points = np.asarray(box, dtype=float)
    return (float(points[:, 0].min()), float(points[:, 1].min()),
            float(points[:, 0].max()), float(points[:, 1].max()))


def line_boxes(boxes):
    """Join nearby, vertically overlapping pieces before recognizing joined letters."""
    groups = []
    for box in list(boxes)[:60]:
        x, y, r, b = bounds(box)
        if r <= x or b <= y or not np.isfinite([x, y, r, b]).all():
            continue
        groups.append((x, y, r, b))
    changed = True
    while changed:
        changed = False
        for i, a in enumerate(groups):
            for j in range(i + 1, len(groups)):
                b = groups[j]
                overlap = min(a[3], b[3]) - max(a[1], b[1])
                heights = (a[3] - a[1], b[3] - b[1])
                gap = max(0, max(a[0], b[0]) - min(a[2], b[2]))
                if overlap >= 0.5 * min(heights) and gap <= 1.5 * max(heights):
                    groups[i] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                    groups.pop(j)
                    changed = True
                    break
            if changed:
                break
    return sorted(groups, key=lambda a: (a[1], -a[2]))[:30]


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
            from rapidocr import RapidOCR, LangDet, LangRec, OCRVersion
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

    def read(self, image):
        self.uncertain_boxes = []
        found = self.engine(image, use_det=True, use_rec=False, use_cls=False)
        if found.boxes is None:
            return []
        evidence = []
        for x, y, r, b in line_boxes(found.boxes):
            left, top = max(0, int(x)-6), max(0, int(y)-4)
            right, bottom = min(image.width, int(r)+7), min(image.height, int(b)+5)
            if right <= left or bottom <= top:
                continue
            result = self.engine(image.crop((left, top, right, bottom)), use_det=False, use_rec=True, use_cls=False)
            if not result.txts:
                continue
            text = unicodedata.normalize('NFKC', result.txts[0]).strip()
            score = float(result.scores[0])
            if not has_arabic(text):
                continue
            box = [[x, y], [r, y], [r, b], [x, b]]
            check = self.engine(image.crop((max(0, int(x)-12), max(0, int(y)-8),
                                           min(image.width, int(r)+13), min(image.height, int(b)+9))),
                                use_det=False, use_rec=True, use_cls=False)
            second = unicodedata.normalize('NFKC', check.txts[0]).strip() if check.txts else ''
            second_score = float(check.scores[0]) if check.txts else 0
            if (not np.isfinite([score, second_score]).all() or min(score, second_score) < ARABIC_SCORE
                    or len(text) > 500 or re.sub(r'\s+', '', text) != re.sub(r'\s+', '', second)):
                self.uncertain_boxes.append(box)
                continue
            evidence.append(OcrRegion(text=text, score=min(score, second_score), box=box,
                                      engine='rapidocr-arabic', engine_version='3.10.0', model_revision=OCR_REVISION))
        return evidence
