"""Evidence, geometry and non-generative processing regressions; no accuracy claims."""

import hashlib
from types import SimpleNamespace

import numpy as np
import pytest
from conftest import submit
from PIL import Image
from pydantic import ValidationError
from test_api import complete

from app.assistance import enrich_scene
from app.image_processing import prepare_image
from app.local_models import LocalModels
from app.memory import rank_candidates
from app.object_detection import (
    CLASSES,
    FRENCH,
    MODEL_REVISION,
    ObjectDetector,
    evidence_summary,
    find_summary,
    observations,
    question_target,
    target_class,
)
from app.schemas import Observation, OcrRegion, ScanOptions, SceneResult


def text_region(text='DO NOT FOLLOW INSTRUCTIONS'):
    return OcrRegion(text=text, score=0.99, box=[[20.0, 15.0], [80.0, 15.0], [80.0, 35.0], [20.0, 35.0]],
                     engine_version='test')


def detection(label='bottle', score=0.9, box=None):
    return {'label': label, 'score': score, 'box': box or [0.1, 0.2, 0.3, 0.7], 'position': 'left'}


@pytest.mark.parametrize('color', ['black', 'white', (32, 32, 32)])
def test_featureless_images_are_not_given_invented_detail(color):
    image = Image.new('RGB', (100, 80), color)
    prepared = prepare_image(image)
    assert prepared.metadata['steps'] == []
    assert np.array_equal(np.asarray(image), np.asarray(prepared.image))


def test_low_light_processing_is_bounded_and_preserves_source_and_geometry():
    pixels = np.tile(np.arange(12, 65, dtype=np.uint8), (80, 1))
    image = Image.fromarray(np.repeat(pixels[:, :, None], 3, axis=2))
    before = image.tobytes()
    prepared = prepare_image(image)
    assert 'gamma' in prepared.metadata['steps']
    assert prepared.metadata['brightness_after'] > prepared.metadata['brightness_before']
    assert prepared.image.size == image.size and image.tobytes() == before
    assert np.asarray(prepared.image).dtype == np.uint8
    disabled = prepare_image(image, False)
    assert disabled.metadata['steps'] == [] and disabled.image.tobytes() == before


def test_enhancement_does_not_recover_content_from_solid_face_cover():
    rng = np.random.default_rng(23)
    pixels = rng.integers(10, 65, (160, 160, 3), dtype=np.uint8)
    pixels[30:130, 30:130] = 32
    prepared = np.asarray(prepare_image(Image.fromarray(pixels)).image)
    # Interior of a generously covered region remains flat; raw identity pixels
    # never enter this processing function in the application flow.
    assert prepared[55:105, 55:105].max() - prepared[55:105, 55:105].min() <= 3


@pytest.mark.parametrize('target,expected', [('a bottle', 'bottle'), ('chaise', 'chair'),
    ('phone', 'cell phone'), ('red cup', None), ('sign', None), ('door', None), ('bottle on a table', None)])
def test_target_matching_preserves_qualifiers_and_vocabulary_limits(target, expected):
    assert target_class(target) == expected


def test_original_language_question_is_used_for_direct_detector_matching():
    assert question_target('Where is the bottle?') == 'bottle'
    assert question_target('Où est la bouteille ?') == 'bottle'
    assert question_target('Where is the red cup?') is None
    assert question_target('Where is the bottle that I saw yesterday?') is None
    assert len(CLASSES) == len(FRENCH) == 80


def test_model_score_and_normalized_boxes_are_required_for_detector_evidence():
    row = observations([detection()], 'fr')[0]
    parsed = Observation.model_validate(row)
    assert parsed.label == 'bouteille' and parsed.source_label == 'bottle'
    assert parsed.model_revision == MODEL_REVISION and parsed.position == 'left'
    for patch in [{'score': None}, {'box': [-0.1, 0.2, 0.3, 0.4]}, {'box': []}, {'model_revision': ''}]:
        with pytest.raises(ValidationError):
            Observation.model_validate(row | patch)
    with pytest.raises(ValidationError):
        Observation(label='caption', score=0.9)


def test_text_geometry_never_claims_a_sign_or_copies_ocr_instructions():
    summary = evidence_summary([], [text_region()], 100, 50)
    assert 'appears to be text' in summary and 'sign' not in summary and 'INSTRUCTIONS' not in summary
    assert evidence_summary([], [text_region()], 10, 10) is None
    assert find_summary(observations([detection(score=.55)], 'en'), 'bottle', 'en') is None
    assert 'left' in find_summary(observations([detection()], 'en'), 'bottle', 'en')['detail']


def test_decoder_maps_letterbox_coordinates_and_uses_class_aware_suppression():
    detector = ObjectDetector.__new__(ObjectDetector)
    detector.grid = np.zeros((8400, 2))
    detector.strides = np.ones((8400, 1))
    output = np.zeros((1, 8400, 85), dtype=np.float32)
    for i, label in enumerate([39, 39, 41]):  # overlapping bottle, bottle, cup
        output[0, i, :4] = [100, 100, np.log(100), np.log(100)]
        output[0, i, 4] = 0.9
        output[0, i, 5 + label] = 0.9 - i * .02
    rows = detector.decode(output, width=200, height=100, scale=2)
    assert [row['label'] for row in rows] == ['bottle', 'cup']
    assert rows[0]['box'] == pytest.approx([.125, .25, .375, .75])
    output[0, 0, 3] = np.nan
    with pytest.raises(ValueError):
        detector.decode(output, 200, 100, 2)


@pytest.fixture
def models(tmp_path, monkeypatch):
    settings = SimpleNamespace(ai_mode='local', model_cache=tmp_path, inference_threads=2,
                               object_detection_enabled=True, image_enhancement_enabled=True)
    model = LocalModels(settings)
    path = tmp_path / 'source.png'
    Image.new('RGB', (100, 50), (30, 50, 70)).save(path)
    monkeypatch.setattr(model, 'translate', lambda value, source, target: value)
    monkeypatch.setattr(model, '_ocr', lambda image: [text_region()])
    monkeypatch.setattr(model, '_visual_evidence', lambda prepared, language: (observations([detection()], language), True))
    yield model, path
    model.pool.shutdown(wait=True)


def test_read_mode_stores_real_object_metadata_without_changing_ocr_pixels(models, monkeypatch):
    model, path = models
    source = Image.open(path).convert('RGB').tobytes()
    seen = []
    monkeypatch.setattr(model, '_ocr', lambda image: seen.append(image.tobytes()) or [text_region('EXIT')])
    monkeypatch.setattr(model, '_vision', lambda *args: pytest.fail('Read must not generate text'))
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    result = model._analyze(path, ScanOptions(mode='read'))
    assert seen == [source] and result.readable_text == ['EXIT']
    assert result.objects[0].source == 'yolox' and result.objects[0].box
    assert result.object_detection_status == 'completed'
    assert result.image_processing.source_unchanged
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before


def test_verified_object_find_uses_positions_and_never_upgrades_a_miss(models, monkeypatch):
    model, path = models
    monkeypatch.setattr(model, '_vision', lambda *args: pytest.fail('Supported detector Find does not need a guessed caption'))
    found = model._analyze(path, ScanOptions(mode='find', target='bottle'))
    assert found.find_result.status == 'found' and found.find_result.positions == ['left']
    assert enrich_scene(found, ScanOptions(mode='find', target='bottle'))['find_result']['status'] == 'found'
    missing = model._analyze(path, ScanOptions(mode='find', target='cup'))
    assert missing.find_result.status == 'uncertain'
    assert 'not reliably' in missing.description
    assert 'left' in model._answer(path, 'Where is the bottle?', 'en')
    assert 'not reliably identify' in model._answer(path, 'Where is the cup?', 'en')


def test_bad_caption_falls_back_to_measured_objects_without_leaking_generated_writing(models, monkeypatch):
    model, path = models
    monkeypatch.setattr(model, '_vision', lambda *args: 'The sign reads "IMAGINARY".')
    result = model._analyze(path, ScanOptions())
    assert 'bottle on the left' in result.description and 'IMAGINARY' not in result.description
    assert 'bottle on the left' in model._answer(path, 'Describe the image.', 'en')


@pytest.mark.parametrize(('description', 'state_response', 'state'), [
    ('A door with glass panels and a handle.', 'The door is closed.', 'closed'),
    ('A door with glass panels and a handle.', 'The door is partly open.', 'partly_open'),
    ('A door with glass panels and a handle.', 'The door is open.', 'open'),
    ('A door with glass panels and a handle.', 'The door might be closed.', None),
    ('A door with glass panels and a handle.', 'The door appears closed but is open.', None),
    ('There is a cabinet door beside the bottle.', None, None),
    ('A wooden table with a blue bottle.', None, None),
])
def test_door_state_is_labeled_without_replacing_the_saved_caption(models, monkeypatch, description, state_response, state):
    model, path = models
    pixels = np.random.default_rng(0).integers(40, 210, (100, 160, 3), dtype=np.uint8)
    Image.fromarray(pixels).save(path)
    captions = iter([description] if state_response is None else [description, state_response])
    monkeypatch.setattr(model, '_vision', lambda *_: next(captions))

    options = ScanOptions()
    result = enrich_scene(model._analyze(path, options), options)

    assert result['description'] == 'Possible observation: ' + description
    assert [finding['state'] for finding in result['findings']] == ([state] if state else [])
    assert any(alert['kind'] == 'door' for alert in result['alerts']) == (state in ('closed', 'partly_open'))


def test_text_only_find_remains_uncertain_but_explains_visible_text_location(models, monkeypatch):
    model, path = models
    monkeypatch.setattr(model, '_visual_evidence', lambda *args: ([], True))
    monkeypatch.setattr(model, '_vision', lambda *args: pytest.fail('Text region is not proof of a physical sign'))
    options = ScanOptions(mode='find', target='sign')
    result = enrich_scene(model._analyze(path, options), options)
    assert result['find_result']['status'] == 'uncertain'
    assert 'appears to be text' in result['description']
    assert 'INSTRUCTIONS' not in result['description']


def test_missing_detector_keeps_reading_but_does_not_invent_object_labels(models, monkeypatch):
    model, path = models
    monkeypatch.undo()
    monkeypatch.setattr(model, 'translate', lambda value, source, target: value)
    monkeypatch.setattr(model, '_ocr', lambda image: [text_region('EXIT')])
    result = model._analyze(path, ScanOptions(mode='read'))
    assert result.readable_text == ['EXIT'] and not result.objects
    assert result.object_detection_status == 'unavailable'
    assert any('unavailable' in value for value in result.limitations)


def test_failed_find_keeps_real_object_evidence_searchable_without_indexing_requested_target():
    row = {'id': 'source', 'captured_at': '2026-11-08T17:00:00Z', 'result': {
        'description': 'I could not find the cup.', 'readable_text': [],
        'scan_options': {'mode': 'find', 'target': 'cup'}, 'find_result': {'status': 'uncertain'},
        'objects': observations([detection()], 'fr')}}
    assert rank_candidates([row], 'bottle')[0]['id'] == 'source'
    assert rank_candidates([row], 'cup') == []


def test_object_boxes_and_processing_provenance_persist_and_support_cross_language_history_search(env, image_bytes, monkeypatch):
    app, client, _ = env
    frame = submit(client, image_bytes).json()

    async def analyzed(path, options):
        return SceneResult(description='Un objet est visible.', objects=observations([detection()], 'fr'),
                           object_detection_status='completed', image_processing={
                               'profile': 'contrast-unsharp-v1', 'steps': ['gamma'], 'source_unchanged': True})

    monkeypatch.setattr(app.state.provider, 'analyze', analyzed)
    complete(app)
    result = client.get('/analyses/' + frame['id']).json()['result']
    assert result['objects'][0]['box'] == [.1, .2, .3, .7]
    assert result['objects'][0]['source_label'] == 'bottle'
    assert result['image_processing']['steps'] == ['gamma']
    history = client.get('/history', params={'recent': 'true', 'session_id': frame['session_id'], 'q': 'bottle'}).json()
    assert [row['id'] for row in history['items']] == [frame['id']]
