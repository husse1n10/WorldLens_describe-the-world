"""Generated-image compatibility tests; no OCR weights or camera accuracy claims."""

import builtins
import importlib.util
import os
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw

from app.schemas import SceneResult


@pytest.fixture
def evaluator():
    spec = importlib.util.spec_from_file_location('arabic_evaluation', Path(__file__).parents[1] / 'scripts/evaluate_arabic.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def arabic_font():
    candidates = [Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts/tahoma.ttf',
                  Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                  Path('/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf')]
    for path in candidates:
        if path.is_file():
            return path
    pytest.skip('An Arabic-capable TrueType test font is not installed.')


def test_auto_renderer_uses_raqm_without_loading_fallback(evaluator, monkeypatch):
    monkeypatch.setattr(evaluator.features, 'check_feature', lambda _: True)
    assert evaluator.choose_renderer() == 'raqm'


@pytest.mark.parametrize('text', ['ممنوع الدخول', 'غرفة ٢٠٤', 'صيدلية Pharmacy'])
def test_no_raqm_renders_connected_arabic_without_direction_argument(evaluator, arabic_font, monkeypatch, text):
    pytest.importorskip('arabic_reshaper', reason='Install optional requirements-arabic.txt for fallback tests.')
    pytest.importorskip('bidi')
    monkeypatch.setattr(evaluator.features, 'check_feature', lambda _: False)
    renderer = evaluator.choose_renderer()
    image = Image.new('RGB', (1000, 240), 'white')
    evaluator.draw_test_text(ImageDraw.Draw(image), (930, 20), text, arabic_font, 64, renderer)
    bbox = ImageChops.difference(image, Image.new('RGB', image.size, 'white')).getbbox()
    assert bbox and 0 < bbox[0] < bbox[2] <= 930 and bbox[3] < image.height
    unshaped = Image.new('RGB', image.size, 'white')
    from PIL import ImageFont
    font = ImageFont.truetype(str(arabic_font), 64, layout_engine=ImageFont.Layout.BASIC)
    ImageDraw.Draw(unshaped).text((930, 20), text, fill='black', font=font, anchor='ra')
    assert ImageChops.difference(image, unshaped).getbbox() is not None


def test_missing_fallback_dependencies_explains_install_before_model_work(evaluator, monkeypatch):
    monkeypatch.setattr(evaluator.features, 'check_feature', lambda _: False)
    original = builtins.__import__

    def missing(name, *args, **kwargs):
        if name == 'arabic_reshaper':
            raise ModuleNotFoundError(name)
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, '__import__', missing)
    with pytest.raises(RuntimeError, match='requirements-arabic.txt'):
        evaluator.choose_renderer()


def test_explicit_raqm_on_unsupported_pillow_has_clear_auto_hint(evaluator, monkeypatch):
    monkeypatch.setattr(evaluator.features, 'check_feature', lambda _: False)
    with pytest.raises(RuntimeError, match='--renderer auto'):
        evaluator.choose_renderer('raqm')


def test_complete_non_raqm_run_keeps_logical_expectations_and_reports_renderer(evaluator, arabic_font, monkeypatch, tmp_path):
    pytest.importorskip('arabic_reshaper', reason='Install optional requirements-arabic.txt for fallback tests.')
    pytest.importorskip('bidi')
    monkeypatch.setattr(evaluator.features, 'check_feature', lambda _: False)
    paths = []

    class FakeModels:
        def __init__(self, _):
            self.pool = self

        def _analyze(self, path, options):
            with Image.open(path) as image:
                ink = ImageChops.difference(image, Image.new('RGB', image.size, 'white')).getbbox()
                assert bool(ink) is (path.stem != 'blank')
            paths.append(path)
            return SceneResult(description='Model stub: renderer plumbing only.')

        def shutdown(self, **_):
            pass

    monkeypatch.setattr(evaluator, 'LocalModels', FakeModels)
    monkeypatch.setattr(evaluator, 'version', lambda _: 'test')
    report = evaluator.evaluate(tmp_path, arabic_font, arabic_font, 'en')
    assert len(report['cases']) == 13 and report['arabic_positive_cases'] == 11
    assert report['text_renderer'] == 'reshaper-bidi'
    room = next(row for row in report['cases'] if row['case'] == 'room_number')
    assert room['expected_arabic'] == ['غرفة ٢٠٤']
    assert all(not path.exists() for path in paths)
