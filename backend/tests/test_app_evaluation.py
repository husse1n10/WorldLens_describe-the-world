"""Evaluation contracts and scoring; fixture responses are not accuracy evidence."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

path = Path(__file__).parents[1] / 'scripts/evaluate_app.py'
spec = importlib.util.spec_from_file_location('app_evaluation', path)
evaluation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(evaluation)


def image_case(identifier='a', **kwargs):
    return {'id': identifier, 'status': 'completed', 'elapsed_ms': 100, **kwargs}


def query(identifier='q', **kwargs):
    return {'id': identifier, 'scope': 'recent', 'status': 'completed', 'elapsed_ms': 25,
            'expected_case_ids': ['a'], 'offered_case_ids': ['a'], 'outcome': 'answered', **kwargs}


def run(images=None, questions=None):
    return {'dataset_label': 'Controlled unit fixtures, not real observations',
            'images': images or [], 'questions': questions or []}


def test_character_errors_preserve_numbers_and_punctuation_and_do_not_silently_clip():
    assert evaluation.edit_distance('السعر ٥٠٠٠', 'السعر ٥٠٠') == 1
    assert evaluation.edit_distance('Keep quiet.', 'Keep quiet') == 1
    assert evaluation.edit_distance(' A\nB ', 'A B') == 0
    with pytest.raises(ValueError):
        evaluation.edit_distance('a' * 4001, '')


def test_missing_human_judgments_are_not_reported_as_accuracy_or_feedback():
    result = evaluation.summarize(run(questions=[query()]))
    assert result['answers']['accuracy_among_judged_answers'] is None
    assert result['feedback']['mean_rating_out_of_five'] is None
    assert 'Not measured' in evaluation.markdown_summary(result)


def test_selected_questions_do_not_inflate_search_and_failures_do_not_count_as_correct_declines():
    rows = [query('selected', scope='selected'), query('good'),
            query('wrong', offered_case_ids=['b']),
            query('ambiguous', offered_case_ids=['b', 'a'], outcome='needs_selection'),
            query('negative', expected_case_ids=[], offered_case_ids=[], outcome='no_evidence'),
            query('failed-negative', status='failed', expected_case_ids=[], offered_case_ids=[])]
    score = evaluation.summarize(run(questions=rows))['search']
    assert score['positive_queries'] == 3 and score['top_source_matches'] == 1
    assert score['queries_with_relevant_evidence_offered'] == 2
    assert score['negative_queries'] == 2 and score['correct_no_evidence'] == 1 and score['failed_queries'] == 1


def test_ocr_failure_and_success_are_visible_and_latency_errors_are_separate():
    images = [image_case('a', ocr_reference='5000', ocr_actual='500'),
              image_case('b', ocr_reference='STOP', ocr_actual='STOP'),
              image_case('c', status='failed', elapsed_ms=500, ocr_reference='X')]
    result = evaluation.summarize(run(images=images))
    assert result['ocr']['cases_with_reference'] == 3 and result['ocr']['completed_cases'] == 2
    assert result['ocr']['exact_cases'] == 1 and result['ocr']['character_error_rate'] == 1 / 8
    assert result['timing']['analysis_success']['samples'] == 2
    assert result['timing']['analysis_failure']['median_ms'] == 500


@pytest.mark.parametrize('bad', [True, -1, float('nan'), float('inf'), '10'])
def test_invalid_timings_are_not_published_as_performance(bad):
    with pytest.raises(ValueError):
        evaluation.distribution([bad])


def test_actual_assessments_keep_uncertainty_separate_and_validate_feedback():
    rows = [query(str(i)) for i in range(4)]
    labels = {'answers': dict(zip(['0', '1', '2', '3'], sorted(evaluation.ASSESSMENTS))),
              'feedback': [{'tester_id': 'anonymous-test-A', 'rating': 4}]}
    result = evaluation.summarize(run(questions=rows), labels)
    assert result['answers']['accuracy_among_judged_answers'] == .5
    assert result['answers']['assessments']['appropriate_abstention'] == 1
    assert result['feedback']['mean_rating_out_of_five'] == 4
    for bad in [{'answers': {'unknown': 'correct'}}, {'answers': {'0': 'guessed-correct'}},
                {'feedback': [{'tester_id': 'a', 'rating': True}]}, {'feedback': [{'tester_id': '', 'rating': 5}]}]:
        with pytest.raises(ValueError):
            evaluation.summarize(run(questions=rows), bad)


def test_http_run_uses_real_endpoint_contracts_and_does_not_export_credentials(tmp_path):
    (tmp_path / 'sample.png').write_bytes(b'fixture upload bytes; real image validation belongs to server')
    dataset = {'consent_confirmed': True, 'images': [{'id': 'sample', 'file': 'sample.png', 'ocr_reference': 'EXIT'}],
               'questions': [{'id': 'read', 'scope': 'selected', 'source_case_id': 'sample', 'question': 'Read it', 'expected_case_ids': ['sample']},
                             {'id': 'search', 'scope': 'recent', 'question': 'Find exit sign', 'expected_case_ids': ['sample']}]}
    requests = []

    def server(request):
        requests.append(request)
        if request.url.path == '/status':
            data = {'mode': 'local', 'consent_version': 'test-consent', 'cloud_processing': False}
        elif request.url.path == '/sessions':
            data = {'id': 'test-session'}
        elif request.url.path.endswith('/consent'):
            assert json.loads(request.content)['cloud_allowed'] is False
            data = {'consent': 'allowed'}
        elif request.url.path == '/analyses':
            data = {'id': 'test-frame', 'status': 'queued'}
        elif request.url.path == '/analyses/test-frame':
            data = {'id': 'test-frame', 'status': 'completed', 'result': {'ocr_evidence': [{'text': 'EXIT'}]}}
        else:
            assert request.url.path == '/questions'
            data = {'answer': 'EXIT', 'outcome': 'answered', 'sources': [{'id': 'test-frame'}]}
        return httpx.Response(200, json=data)

    with httpx.Client(base_url='http://127.0.0.1:8000', transport=httpx.MockTransport(server),
                      headers={'Authorization': 'Bearer TEST-CREDENTIAL-NOT-REPORT-DATA'}) as client:
        result = evaluation.run_evaluation(client, dataset, tmp_path, pause=lambda _: None)
    assert result['questions'][0]['offered_case_ids'] == ['sample']
    assert result['images'][0]['ocr_actual'] == 'EXIT'
    assert 'TEST-CREDENTIAL' not in json.dumps(result)
    assert evaluation.summarize(result)['search']['positive_queries'] == 1
    assert all(request.url.host == '127.0.0.1' for request in requests)


@pytest.mark.parametrize('mode,cloud', [('demo', False), ('remote', True), ('hf_space', True)])
def test_fake_or_cloud_modes_are_not_scored_as_local_model_accuracy(tmp_path, mode, cloud):
    (tmp_path / 'image.png').write_bytes(b'fixture')
    dataset = {'consent_confirmed': True, 'images': [{'id': 'a', 'file': 'image.png'}], 'questions': []}
    with httpx.Client(base_url='http://localhost', transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={'mode': mode, 'cloud_processing': cloud}))) as client:
        with pytest.raises(ValueError, match='local AI'):
            evaluation.run_evaluation(client, dataset, tmp_path)


def test_executable_zip_rescores_frozen_results_without_accessing_server_or_overwriting_feedback(tmp_path):
    build_path = Path(__file__).parents[2] / 'scripts/build_evaluation_tools.py'
    module_spec = importlib.util.spec_from_file_location('build_evaluation', build_path)
    builder = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(builder)
    archive = builder.build(tmp_path / 'tools.zip')
    source = tmp_path / 'frozen.json'
    source.write_text(json.dumps(run(images=[image_case()], questions=[query()])))
    output = tmp_path / 'report'
    output.mkdir()
    (output / 'judgments.json').write_text('preserve operator work')
    result = subprocess.run([sys.executable, str(archive), '--summarize', str(source), '--output', str(output)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert (output / 'judgments.json').read_text() == 'preserve operator work'
    assert json.loads((output / 'summary.json').read_text())['answers']['human_judged'] == 0
    assert 'Not measured' in (output / 'summary.md').read_text()
