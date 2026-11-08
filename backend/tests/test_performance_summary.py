import importlib.util
import json
from pathlib import Path


spec = importlib.util.spec_from_file_location('performance_summary', Path(__file__).parents[1] / 'scripts/summarize_performance.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_distribution_separates_errors_and_never_exports_private_fields():
    rows = [{'event': 'http_request', 'method': 'POST', 'route': '/questions', 'status': 200,
             'duration_ms': value, 'question': 'PRIVATE PROMPT', 'request_id': 'PRIVATE ID'} for value in [1, 2, 3, 4, 100]]
    rows += [{'event': 'http_request', 'method': 'POST', 'route': '/questions', 'status': 500, 'duration_ms': 800},
             {'event': 'http_request', 'method': 'POST', 'route': '/PRIVATE-ID?token=SECRET', 'status': 200, 'duration_ms': 1}]
    report = module.summarize(map(json.dumps, rows))
    question = report['requests'][0]
    assert question['success'] == {'samples': 5, 'median_ms': 3, 'p95_ms': 100, 'max_ms': 100}
    assert question['error']['samples'] == 1 and question['error']['median_ms'] == 800
    assert 'PRIVATE' not in json.dumps(report) and 'SECRET' not in json.dumps(report)


def test_legacy_invalid_and_nonfinite_timings_are_not_samples():
    rows = [{'event': 'analysis_finished', 'outcome': 'completed', 'duration_ms': value}
            for value in [None, True, '4', -1, float('nan'), float('inf'), 20]]
    report = module.summarize([*map(json.dumps, rows), '{invalid', '[]'])
    assert report['background_analysis']['completed']['samples'] == 1
    assert report['background_analysis']['completed']['median_ms'] == 20
    assert report['malformed_lines_ignored'] == 2
    assert report['requests'][0]['success']['median_ms'] is None
    json.dumps(report, allow_nan=False)


def test_pending_counts_are_observations_not_unique_deletions():
    rows = [{'event': 'retention_delete_pending', 'count': 3}] * 2 + [
        {'event': 'retention_cleanup', 'count': 5, 'duration_ms': 10},
        {'event': 'retention_cleanup_failed'}]
    report = module.summarize(map(json.dumps, rows))['retention']
    assert report['removed_frame_rows'] == 5
    assert report['pending_file_observations'] == 2 and report['max_pending_files_observed'] == 3
    assert report['failed_sweeps'] == 1 and report['sweep']['samples'] == 1


def test_model_stages_separate_cold_warm_errors_and_reuse_without_content():
    rows = [{'event': 'inference_stage', 'stage': 'ocr', 'phase': phase,
             'outcome': outcome, 'duration_ms': duration, 'text': 'PRIVATE OCR',
             'image_path': '/PRIVATE/image.jpg', 'model': 'PRIVATE MODEL'}
            for phase, outcome, duration in [('cold', 'completed', 1200),
                                              ('warm', 'completed', 80),
                                              ('warm', 'completed', 100),
                                              ('warm', 'failed', 30)]]
    rows += [{'event': 'ocr_reused', 'outcome': 'verified', 'count': 4},
             {'event': 'ocr_reused', 'outcome': 'unverified'},
             {'event': 'inference_stage', 'stage': 'PRIVATE STAGE', 'phase': 'warm',
              'outcome': 'completed', 'duration_ms': 10},
             {'event': 'inference_stage', 'stage': ['ocr'], 'phase': 'warm',
              'outcome': 'completed', 'duration_ms': 10}]
    report = module.summarize(map(json.dumps, rows))
    stages = {(row['phase'], row['outcome']): row for row in report['model_stages']}
    assert len(stages) == 3
    assert stages[('cold', 'completed')]['median_ms'] == 1200
    assert stages[('warm', 'completed')]['samples'] == 2
    assert stages[('warm', 'completed')]['median_ms'] == 90
    assert stages[('warm', 'failed')]['samples'] == 1
    assert report['verified_ocr_reuse_count'] == 1
    assert 'PRIVATE' not in json.dumps(report)
