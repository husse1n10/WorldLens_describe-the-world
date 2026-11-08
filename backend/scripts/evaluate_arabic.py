"""Real Arabic OCR/translation on generated development images, not camera accuracy."""

import argparse
import json
import platform
import sys
import tempfile
import time
import unicodedata
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.arabic_text import OCR_REVISION, TRANSLATION_REVISION, has_arabic  # noqa: E402
from app.local_models import LocalModels  # noqa: E402
from app.schemas import ScanOptions  # noqa: E402

CASES = [
    ('no_entry', ['ممنوع الدخول']), ('exit', ['خروج']), ('pharmacy', ['صيدلية']),
    ('room_number', ['غرفة ٢٠٤']), ('emergency_exit', ['مخرج الطوارئ']),
    ('no_smoking', ['ممنوع التدخين']), ('price_challenge', ['السعر ٥٠٠٠ ليرة']),
    ('mixed_lines', ['صيدلية', 'OPEN 24']), ('mixed_line', ['صيدلية Pharmacy']),
    ('small_text', ['ممنوع الدخول']), ('blurred', ['ممنوع الدخول']),
    ('latin_only', ['OPEN 24', 'EXIT 204']), ('blank', []),
]


def normalize(value):
    return ' '.join(unicodedata.normalize('NFKC', value).split())


def choose_renderer(requested='auto'):
    if requested not in ('auto', 'raqm', 'basic'):
        raise ValueError('Unknown text renderer.')
    has_raqm = features.check_feature('raqm')
    if requested == 'raqm' and not has_raqm:
        raise RuntimeError('RAQM was requested, but this Pillow installation does not have it. Use --renderer auto.')
    if requested == 'raqm' or (requested == 'auto' and has_raqm):
        return 'raqm'
    try:
        import arabic_reshaper  # noqa: F401
        from bidi.algorithm import get_display  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            'The non-RAQM renderer needs arabic-reshaper and python-bidi. '
            'From backend, install the updated requirements-arabic.txt with your virtual-environment Python.'
        ) from exc
    return 'reshaper-bidi'


def draw_test_text(draw, position, text, font_path, size, renderer):
    """Shape only generated pixels; OCR expectations keep logical Unicode text."""
    raqm = renderer == 'raqm'
    font = ImageFont.truetype(str(font_path), size,
                             layout_engine=ImageFont.Layout.RAQM if raqm else ImageFont.Layout.BASIC)
    if raqm:
        draw.text(position, text, fill='black', font=font, anchor='ra',
                  direction='rtl' if has_arabic(text) else 'ltr')
    else:
        if has_arabic(text):
            import arabic_reshaper
            from bidi.algorithm import get_display
            text = get_display(arabic_reshaper.reshape(text))
        # BASIC cannot accept a direction argument. Text is already in visual order.
        draw.text(position, text, fill='black', font=font, anchor='ra')


def evaluate(cache, font_path, latin_font, language, renderer='auto'):
    renderer = choose_renderer(renderer)
    models = LocalModels(SimpleNamespace(ai_mode='local', model_cache=cache, inference_threads=2, arabic_text_enabled=True))
    rows = []
    try:
        with tempfile.TemporaryDirectory(prefix='arabic-smoke-') as temporary:
            for name, lines in CASES:
                image = Image.new('RGB', (1000, max(240, len(lines)*160+40)), 'white')
                draw = ImageDraw.Draw(image)
                size = 24 if name == 'small_text' else 64
                for i, text in enumerate(lines):
                    arabic = has_arabic(text)
                    draw_test_text(draw, (930, 20+i*160), text,
                                   font_path if arabic else latin_font, size, renderer)
                if name == 'blurred':
                    image = image.filter(ImageFilter.GaussianBlur(2))
                path = Path(temporary) / (name+'.png')
                image.save(path)
                started = time.perf_counter()
                result = models._analyze(path, ScanOptions(mode='read', language=language))
                found = [r.text for r in result.ocr_evidence if r.engine == 'rapidocr-arabic']
                expected = [text for text in lines if has_arabic(text)]
                rows.append({'case': name, 'expected_arabic': expected, 'actual_arabic': found,
                             'exact_arabic': normalize(' '.join(expected)) == normalize(' '.join(found)),
                             'display': result.readable_text,
                             'translations': [t.model_dump() for t in result.text_translations],
                             'seconds': round(time.perf_counter()-started, 3)})
    finally:
        models.pool.shutdown(wait=True)
    return {'scope': 'Generated printed-text development cases only; not held-out camera, scene-understanding, or device acceptance.',
            'python': platform.python_version(), 'rapidocr': version('rapidocr'), 'onnxruntime': version('onnxruntime'),
            'torch': version('torch'), 'transformers': version('transformers'),
            'font': font_path.name, 'latin_font': latin_font.name,
            'answer_language': language, 'text_renderer': renderer,
            'reshaper_version': version('arabic-reshaper') if renderer == 'reshaper-bidi' else None,
            'bidi_version': version('python-bidi') if renderer == 'reshaper-bidi' else None,
            'ocr_revision': OCR_REVISION, 'translation_revision': TRANSLATION_REVISION,
            'arabic_positive_cases': sum(bool(row['expected_arabic']) for row in rows),
            'exact_arabic_positive': sum(bool(row['expected_arabic']) and row['exact_arabic'] for row in rows),
            'negative_cases': sum(not row['expected_arabic'] for row in rows),
            'false_arabic_on_negative_cases': sum(not row['expected_arabic'] and bool(row['actual_arabic']) for row in rows),
            'cases': rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-cache', type=Path, default=Path('models-cache'))
    parser.add_argument('--font', type=Path, required=True)
    parser.add_argument('--latin-font', type=Path)
    parser.add_argument('--language', choices=['en', 'fr'], default='en')
    parser.add_argument('--renderer', choices=['auto', 'raqm', 'basic'], default='auto',
                        help='Auto uses RAQM when available, otherwise reshaper + bidi with BASIC layout.')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = evaluate(args.model_cache, args.font, args.latin_font or args.font, args.language, args.renderer)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(f"Arabic exact positives: {report['exact_arabic_positive']}/{report['arabic_positive_cases']}; "
          f"false Arabic on negatives: {report['false_arabic_on_negative_cases']}/{report['negative_cases']}. "
          'Inspect all readings and translations; this is not a general accuracy score.')


if __name__ == '__main__':
    main()
