"""Measure protected-pixel object detection and enhancement on consented images.

No network inference or VLM is used. Optional dark/soft variants are artificial
development cases, not a camera benchmark. Download privacy/objects first.
"""

import argparse
import io
import json
import sys
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageEnhance, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.image_processing import prepare_image  # noqa: E402
from app.media import normalize_image  # noqa: E402
from app.object_detection import MODEL_REVISION, ObjectDetector  # noqa: E402
from app.privacy import FaceRedactor  # noqa: E402


def evaluate(paths, cache, variants=False):
    started = perf_counter()
    detector = ObjectDetector(cache)
    load_seconds = round(perf_counter() - started, 4)
    redactor = FaceRedactor(cache)
    cases = []
    for path in paths:
        protected = redactor.apply(normalize_image(path.read_bytes()))
        with Image.open(io.BytesIO(protected.jpeg)) as image:
            original = image.convert('RGB')
        inputs = [('original', original)]
        if variants:
            inputs += [('artificial_dark_0.3', ImageEnhance.Brightness(original).enhance(0.3)),
                       ('artificial_blur_1.2', original.filter(ImageFilter.GaussianBlur(1.2)))]
        for name, image in inputs:
            started = perf_counter()
            before = detector.detect(image)
            before_seconds = perf_counter() - started
            started = perf_counter()
            prepared = prepare_image(image)
            preparation_seconds = perf_counter() - started
            started = perf_counter()
            after = detector.detect(prepared.image)
            after_seconds = perf_counter() - started
            cases.append({'file': path.name, 'variant': name, 'faces_covered': protected.faces,
                          'processing': prepared.metadata, 'quality_issues': prepared.issues,
                          'original_detections': before, 'enhanced_detections': after,
                          'original_inference_seconds': round(before_seconds, 4),
                          'preparation_seconds': round(preparation_seconds, 4),
                          'enhanced_inference_seconds': round(after_seconds, 4)})
    return {'scope': 'Protected-pixel CPU component evaluation; no VLM, database, speech, phone or accuracy estimate.',
            'model_revision': MODEL_REVISION, 'model_load_seconds': load_seconds,
            'scores': 'Uncalibrated model scores; increases do not establish improved accuracy.', 'cases': cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', nargs='+', type=Path, required=True)
    parser.add_argument('--model-cache', type=Path, default=Path('models-cache'))
    parser.add_argument('--variants', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = evaluate(args.images, args.model_cache, args.variants)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(f'Recorded {len(result["cases"])} component cases in {args.output}. Inspect all detections against the images.')


if __name__ == '__main__':
    main()
