"""Controlled retrieval metadata and API behavior, not camera/model accuracy."""

import io
from datetime import timedelta

import pytest
from conftest import allowed_session, submit
from PIL import Image
from test_api import complete

from app.memory import needs_selection, rank_candidates, retrieve
from app.models import Analysis, utcnow
from app.repository import question_source


def frame(identifier, description='', text=None, **extra):
    return {'id': identifier, 'captured_at': '2026-11-05T10:00:00+00:00',
            'image_sha256': identifier, 'result': {'description': description, 'readable_text': text or []}, **extra}


def test_ocr_and_generated_caption_matches_remain_distinguishable():
    values = [frame('ocr', text=['CAFÉ SORTIE']), frame('caption', 'A cafe exit sign')]
    result = rank_candidates(values, 'Où est la sortie du café ?', alternate_query='Where is the cafe exit?')
    assert {r['id'] for r in result} == {'ocr', 'caption'}
    assert result[0]['id'] == 'ocr' and result[0]['retrieval']['ocr_overlap'] == 1
    assert needs_selection(result)  # Two plausible different frames; do not silently pick newest.
    assert all('image_sha256' not in row for row in result)


def test_original_ocr_words_survive_translation_and_unrelated_queries_abstain():
    values = [frame('sign', text=['ENTRÉE']), frame('cup', 'A red cup')]
    assert rank_candidates(values, 'entrée', alternate_query='entrance')[0]['id'] == 'sign'
    assert rank_candidates(values, 'bicycle') == []


def test_find_miss_and_requested_target_are_not_positive_text_evidence():
    missing = frame('missing', 'I cannot identify the red cup')
    missing['search_text'] = 'red cup'
    missing['result'].update(scan_options={'mode': 'find', 'target': 'red cup'}, find_result={'status': 'uncertain'})
    assert rank_candidates([missing], 'red cup') == []
    missing['result']['readable_text'] = ['EXIT']
    assert rank_candidates([missing], 'EXIT')[0]['retrieval']['ocr_overlap'] == 1


@pytest.mark.parametrize('vector', [[], [0, 0], [float('nan'), 0], [[1, 0]], ['bad', 0], [1, 0, 0]])
def test_invalid_embeddings_do_not_break_or_invent_matches(vector):
    value = frame('f', embedding=vector, embedding_model='clip')
    assert rank_candidates([value], 'unrelated', [1, 0], 'clip') == []


def test_embedding_model_mismatch_is_ignored():
    value = frame('f', embedding=[1, 0], embedding_model='old')
    assert rank_candidates([value], 'unrelated', [1, 0], 'new') == []


def test_identical_protected_images_are_deduplicated_before_ambiguity_check():
    values = [frame('old', 'A cup', image_sha256='same'), frame('new', 'A cup', image_sha256='same', captured_at='2026-11-05T10:01:00+00:00')]
    result = rank_candidates(values, 'cup')
    assert [row['id'] for row in result] == ['new'] and not needs_selection(result)


def seed_two_frames(app, client):
    session = allowed_session(client)
    frames = []
    for sequence, color in enumerate(['red', 'blue']):
        buffer = io.BytesIO()
        Image.new('RGB', (64, 48), color).save(buffer, 'JPEG')
        item = submit(client, buffer.getvalue(), session_id=session, sequence=sequence).json()
        complete(app)
        frames.append(item)
        with app.state.factory.begin() as db:
            db.get(Analysis, item['id']).result = {'description': f'A {color} cup', 'readable_text': []}
    return session, frames


def test_ambiguous_question_is_saved_without_inference_then_explicit_choice_answers(env, monkeypatch):
    app, client, _ = env
    session, frames = seed_two_frames(app, client)
    original = app.state.provider.answer

    async def forbidden(*args): pytest.fail('Ambiguous retrieval invoked vision')
    monkeypatch.setattr(app.state.provider, 'answer', forbidden)
    response = client.post('/questions', json={'session_id': session, 'question': 'cup', 'language': 'fr'})
    assert response.status_code == 200
    result = response.json()
    assert result['outcome'] == 'needs_selection' and result['sources'] == [] and result['analysis_id'] is None
    assert {row['id'] for row in result['candidates']} == {row['id'] for row in frames}
    assert all('retrieval' not in row and 'expires_at' in row for row in result['candidates'])
    history = client.get(f'/sessions/{session}/questions').json()['items']
    assert history[0]['id'] == result['id'] and history[0]['outcome'] == 'needs_selection'
    assert client.post('/speech-text', json={'question_id': result['id']}).json()['language'] == 'fr'
    monkeypatch.setattr(app.state.provider, 'answer', original)
    selected = client.post('/questions', json={'analysis_id': frames[0]['id'], 'question': 'cup'})
    assert selected.status_code == 200 and selected.json()['sources'][0]['id'] == frames[0]['id']


def test_future_expired_and_other_session_frames_are_excluded(env):
    app, client, cfg = env
    session, frames = seed_two_frames(app, client)
    other, _ = seed_two_frames(app, client)
    with app.state.factory.begin() as db:
        db.get(Analysis, frames[0]['id']).captured_at = utcnow() + timedelta(minutes=1)
        db.get(Analysis, frames[1]['id']).expires_at = utcnow() - timedelta(seconds=1)
    assert retrieve(app.state.factory, session, 'cup') == []
    assert len(retrieve(app.state.factory, other, 'cup')) == 2
    with pytest.raises(Exception) as error:
        question_source(app.state.factory, cfg, frames[1]['id'], include_ocr=True)
    assert error.value.status_code == 404


def test_revocation_during_ambiguous_retrieval_prevents_history_and_candidate_response(env, monkeypatch):
    app, client, cfg = env
    session, _ = seed_two_frames(app, client)
    original = retrieve

    def revoked(*args, **kwargs):
        from app.consent import revoke
        result = original(*args, **kwargs)
        revoke(app.state.factory, cfg, session)
        return result

    monkeypatch.setattr('app.main.retrieve', revoked)
    response = client.post('/questions', json={'session_id': session, 'question': 'cup'})
    assert response.status_code == 403 and 'candidates' not in response.json()
