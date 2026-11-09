"""Camera-free HTTP evaluation with explicit ground truth and human judgments.

Uploads only the files selected by the supplied dataset to a loopback WorldLens
server. No camera/microphone, cloud inference, auto-grading by an LLM or training.
Run --help from the existing backend environment. Normal server expiry applies.
"""

import argparse
import json
import math
import statistics
import sys
import time
import unicodedata
from datetime import datetime, timezone
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

ASSESSMENTS = {'correct', 'incorrect', 'appropriate_abstention', 'unnecessary_abstention'}


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', value).split())


def edit_distance(reference, actual):
    reference, actual = normalized(reference), normalized(actual)
    if max(len(reference), len(actual)) > 4000:
        raise ValueError('OCR comparison is limited to 4000 characters per case; do not silently truncate.')
    previous = list(range(len(actual) + 1))
    for i, left in enumerate(reference, 1):
        current = [i]
        for j, right in enumerate(actual, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def distribution(values):
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0 for value in values):
        raise ValueError('Timings must be finite nonnegative numbers.')
    values = sorted(values)
    return {'samples': len(values), 'median_ms': round(statistics.median(values), 3) if values else None,
            'p95_ms': round(values[math.ceil(.95 * len(values)) - 1], 3) if values else None}


def summarize(run, judgments=None):
    judgments = judgments or {}
    images, questions = run['images'], run['questions']
    ocr = [row for row in images if 'ocr_reference' in row]
    completed_ocr = [row for row in ocr if row['status'] == 'completed']
    reference_chars = sum(len(normalized(row['ocr_reference'])) for row in completed_ocr)
    errors = sum(edit_distance(row['ocr_reference'], row.get('ocr_actual', '')) for row in completed_ocr)
    searches = [row for row in questions if row['scope'] == 'recent']
    positive = [row for row in searches if row['expected_case_ids']]
    negative = [row for row in searches if not row['expected_case_ids']]
    first = sum(row['status'] == 'completed' and bool(row.get('offered_case_ids'))
                and row['offered_case_ids'][0] in row['expected_case_ids'] for row in positive)
    any_match = sum(row['status'] == 'completed' and bool(set(row.get('offered_case_ids', [])) & set(row['expected_case_ids']))
                    for row in positive)
    declined = sum(row['status'] == 'completed' and row.get('outcome') == 'no_evidence'
                   and not row.get('offered_case_ids') for row in negative)
    completed_ids = {row['id'] for row in questions if row['status'] == 'completed'}
    labels = judgments.get('answers', {})
    if not isinstance(labels, dict) or any(key not in completed_ids or not isinstance(label, str) or label not in ASSESSMENTS for key, label in labels.items()):
        raise ValueError('Judgments must name completed question IDs and use a documented assessment.')
    counts = {label: list(labels.values()).count(label) for label in sorted(ASSESSMENTS)}
    feedback = judgments.get('feedback', [])
    ratings = []
    testers = set()
    for row in feedback:
        rating = row.get('rating')
        if not row.get('tester_id') or not isinstance(rating, int) or isinstance(rating, bool) or not 1 <= rating <= 5:
            raise ValueError('Actual feedback needs a tester ID and an integer rating from 1 to 5.')
        if row['tester_id'] in testers:
            raise ValueError('Use one feedback entry per tester; do not count a person twice.')
        testers.add(row['tester_id'])
        ratings.append(rating)
    correct = counts['correct']
    judged_answers = counts['correct'] + counts['incorrect']
    return {
        'dataset_label': run['dataset_label'],
        'scope': 'Selected cases only. Known development images are not general camera accuracy. Voice/phone not measured.',
        'images': {'submitted': len(images), 'completed': sum(row['status'] == 'completed' for row in images)},
        'timing': {
            'meaning': 'Client wall time: upload through analysis-ready; typed question through API reply. Includes queue/loading. No inferred cold/warm labels.',
            'analysis_success': distribution([row['elapsed_ms'] for row in images if row['status'] == 'completed']),
            'analysis_failure': distribution([row['elapsed_ms'] for row in images if row['status'] != 'completed']),
            'question_success': distribution([row['elapsed_ms'] for row in questions if row['status'] == 'completed']),
            'question_failure': distribution([row['elapsed_ms'] for row in questions if row['status'] != 'completed']),
        },
        'ocr': {'cases_with_reference': len(ocr), 'completed_cases': len(completed_ocr),
                'exact_cases': sum(normalized(row['ocr_reference']) == normalized(row.get('ocr_actual', '')) for row in completed_ocr),
                'reference_characters': reference_chars, 'character_edits': errors,
                'character_error_rate': errors / reference_chars if reference_chars else None,
                'normalization': 'Unicode NFKC and whitespace only; punctuation and digits remain significant.',
                'meaning': 'Raw accepted OCR, not translated meaning or permission to assert prices. Failed cases are reported separately.'},
        'search': {'positive_queries': len(positive), 'top_source_matches': first,
                   'queries_with_relevant_evidence_offered': any_match,
                   'negative_queries': len(negative), 'correct_no_evidence': declined,
                   'failed_queries': sum(row['status'] != 'completed' for row in searches),
                   'meaning': 'Recent-memory queries only. Selected-frame questions do not inflate search quality. Offered candidates are not necessarily answered questions.'},
        'answers': {'completed': len(completed_ids), 'human_judged': len(labels), 'assessments': counts,
                    'accuracy_among_judged_answers': correct / judged_answers if judged_answers else None,
                    'meaning': 'Human labels only; abstention is separate. Missing judgments mean not measured.'},
        'feedback': {'testers': len(ratings), 'mean_rating_out_of_five': statistics.mean(ratings) if ratings else None,
                     'meaning': 'Actual feedback only. Missing responses mean not collected.'},
    }


def validate_dataset(dataset, image_root):
    if dataset.get('consent_confirmed') is not True:
        raise ValueError('Use only images you have permission to test, with agreement from anyone pictured.')
    images, questions = dataset.get('images'), dataset.get('questions')
    if not isinstance(images, list) or not 1 <= len(images) <= 50 or not isinstance(questions, list) or len(questions) > 200:
        raise ValueError('Choose 1-50 image cases and at most 200 questions.')
    ids = [row['id'] for row in images]
    qids = [row['id'] for row in questions]
    if any(not isinstance(value, str) or not 1 <= len(value) <= 80 for value in ids + qids):
        raise ValueError('Case IDs must be strings of 1-80 characters.')
    if len(set(ids)) != len(ids) or len(set(qids)) != len(qids):
        raise ValueError('Image and question IDs must be unique within their lists.')
    for row in images:
        if 'ocr_reference' in row and (not isinstance(row['ocr_reference'], str) or len(row['ocr_reference']) > 4000):
            raise ValueError('OCR reference must be a string of at most 4000 characters.')
        path = (image_root / row['file']).resolve()
        if image_root not in path.parents or path.suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp'):
            raise ValueError('Select JPEG/PNG/WebP files inside the explicit image root.')
        if not 0 < path.stat().st_size <= 6 * 1024 * 1024:
            raise ValueError('Images must be nonempty and no larger than 6 MB.')
        if row.get('mode', 'read') not in ('read', 'describe', 'find') or row.get('language', 'en') not in ('en', 'fr'):
            raise ValueError('Choose an existing scan mode and English/French.')
        if (row.get('mode') == 'find') != bool(row.get('target')):
            raise ValueError('Only Find cases may contain a nonempty target.')
    for row in questions:
        if ('expected_case_ids' not in row or not isinstance(row['expected_case_ids'], list)
                or any(not isinstance(value, str) for value in row['expected_case_ids'])):
            raise ValueError('State the expected case IDs explicitly; use an empty list for a negative question.')
        if row.get('scope', 'recent') not in ('recent', 'selected') or not row.get('question', '').strip():
            raise ValueError('Questions need text and a selected/recent scope.')
        if row.get('scope') == 'selected' and row.get('source_case_id') not in ids:
            raise ValueError('Selected questions must name an image case.')
        if row.get('language', 'en') not in ('en', 'fr') or not set(row.get('expected_case_ids', [])) <= set(ids):
            raise ValueError('Question ground truth must name known cases and English/French.')


def read_json_response(response):
    response.raise_for_status()
    return response.json()


def run_evaluation(client, dataset, image_root, timeout=180, interval=.5, clock=time.perf_counter, pause=time.sleep):
    validate_dataset(dataset, image_root)
    caps = read_json_response(client.get('/status'))
    if caps.get('mode') != 'local' or caps.get('cloud_processing'):
        raise ValueError('Evaluation requires local AI. Synthetic demo/cloud responses are not measured as local accuracy.')
    session = read_json_response(client.post('/sessions'))['id']
    read_json_response(client.post(f'/sessions/{session}/consent', json={
        'decision': 'allow', 'cloud_allowed': False, 'version': caps['consent_version']}))
    result = {'format_version': 1, 'dataset_label': dataset.get('dataset_label', 'Operator-selected cases'),
              'created_at': datetime.now(timezone.utc).isoformat(), 'session_id': session,
              'server': {key: caps.get(key) for key in ('mode', 'schema_version', 'model', 'retention_minutes',
                                                      'object_detection_enabled', 'image_enhancement_enabled')},
              'images': [], 'questions': []}
    frames = {}
    for sequence, case in enumerate(dataset['images'], 1):
        started = clock()
        row = {'id': case['id'], 'file': case['file'], 'status': 'failed'}
        if 'ocr_reference' in case:
            row['ocr_reference'] = case['ocr_reference']
        try:
            path = image_root / case['file']
            with path.open('rb') as image:
                job = read_json_response(client.post('/analyses', data={
                    'session_id': session, 'request_id': str(uuid4()), 'sequence': str(sequence),
                    'captured_at': datetime.now(timezone.utc).isoformat(), 'language': case.get('language', 'en'),
                    'scan_mode': case.get('mode', 'read'), 'target': case.get('target', ''),
                }, files={'image': (path.name, image)}))
            while job['status'] in ('queued', 'running'):
                if clock() - started > timeout:
                    raise TimeoutError('Analysis did not complete within the evaluation deadline.')
                pause(interval)
                job = read_json_response(client.get('/analyses/' + job['id']))
            row.update(status=job['status'], analysis_id=job['id'], result=job.get('result'))
            if job['status'] == 'completed':
                frames[case['id']] = job['id']
                row['ocr_actual'] = ' '.join(item['text'] for item in (job.get('result') or {}).get('ocr_evidence', []))
        except (httpx.HTTPError, OSError, ValueError, KeyError, TimeoutError) as error:
            row['error_type'] = type(error).__name__
        row['elapsed_ms'] = round((clock() - started) * 1000, 3)
        result['images'].append(row)
    reverse = {value: key for key, value in frames.items()}
    for case in dataset['questions']:
        scope = case.get('scope', 'recent')
        started = clock()
        row = {'id': case['id'], 'scope': scope, 'question': case['question'],
               'expected_case_ids': case.get('expected_case_ids', []), 'status': 'failed'}
        try:
            source = ({'analysis_id': frames[case['source_case_id']]} if scope == 'selected'
                      else {'session_id': session, 'recent_seconds': 900})
            reply = read_json_response(client.post('/questions', json={
                'question': case['question'], 'language': case.get('language', 'en'), **source}))
            offered = reply.get('sources') or reply.get('candidates') or []
            row.update(status='completed', answer=reply['answer'], outcome=reply['outcome'],
                       offered_case_ids=[reverse.get(item['id'], 'unknown_source') for item in offered])
        except (httpx.HTTPError, OSError, ValueError, KeyError) as error:
            row['error_type'] = type(error).__name__
        row['elapsed_ms'] = round((clock() - started) * 1000, 3)
        result['questions'].append(row)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--dataset', type=Path)
    source.add_argument('--sample-generated', action='store_true', help='Use the five previously supplied generated signs; not held-out data.')
    source.add_argument('--summarize', type=Path, help='Rescore an existing run without any server requests.')
    parser.add_argument('--images-root', type=Path)
    parser.add_argument('--base-url', default='http://127.0.0.1:8000')
    parser.add_argument('--env-file', type=Path, default=Path('.env'))
    parser.add_argument('--judgments', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.summarize:
        result = json.loads(args.summarize.read_text(encoding='utf-8'))
    else:
        url = urlsplit(args.base_url)
        if (url.scheme not in ('http', 'https') or url.hostname not in ('127.0.0.1', 'localhost', '::1')
                or url.username or url.password or url.query or url.fragment or url.path not in ('', '/')):
            parser.error('Use a loopback server origin without credentials, query or path.')
        if not args.images_root:
            parser.error('--images-root is required for a new run.')
        from dotenv import dotenv_values

        token = dotenv_values(args.env_file).get('APP_TOKEN')
        if not token:
            parser.error('APP_TOKEN is missing from the selected environment file.')
        if args.sample_generated:
            sample = files(__package__).joinpath('generated-signs.json') if __package__ else Path(__file__).resolve().parents[2] / 'docs/evaluation/generated-signs.json'
            dataset = json.loads(sample.read_text(encoding='utf-8'))
        else:
            dataset = json.loads(args.dataset.read_text(encoding='utf-8'))
        with httpx.Client(base_url=args.base_url, headers={'Authorization': 'Bearer ' + token},
                          timeout=190, trust_env=False) as client:
            result = run_evaluation(client, dataset, args.images_root.resolve())
    labels = json.loads(args.judgments.read_text(encoding='utf-8')) if args.judgments else None
    summary = summarize(result, labels)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / 'run.json').write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    (args.output / 'summary.md').write_text(markdown_summary(summary), encoding='utf-8')
    template = args.output / 'judgments.json'
    if not template.exists():
        template.write_text(json.dumps({'answers': {}, 'feedback': [], 'completed_question_ids': [
            row['id'] for row in result['questions'] if row['status'] == 'completed']}, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False))


def markdown_summary(summary):
    def show(value):
        return 'Not measured' if value is None else str(round(value, 4) if isinstance(value, float) else value)

    timing = summary['timing']
    ocr, search, answers, feedback = (summary[key] for key in ('ocr', 'search', 'answers', 'feedback'))
    rows = [
        ('Images completed / submitted', f"{summary['images']['completed']} / {summary['images']['submitted']}"),
        ('Analysis success median / p95 (ms)', f"{show(timing['analysis_success']['median_ms'])} / {show(timing['analysis_success']['p95_ms'])}"),
        ('Question success median / p95 (ms)', f"{show(timing['question_success']['median_ms'])} / {show(timing['question_success']['p95_ms'])}"),
        ('Failed analyses / questions', f"{timing['analysis_failure']['samples']} / {timing['question_failure']['samples']}"),
        ('Exact OCR / completed reference cases', f"{ocr['exact_cases']} / {ocr['completed_cases']}"),
        ('OCR character error rate', show(ocr['character_error_rate'])),
        ('Top source correct / positive recent queries', f"{search['top_source_matches']} / {search['positive_queries']}"),
        ('Relevant source offered / positive recent queries', f"{search['queries_with_relevant_evidence_offered']} / {search['positive_queries']}"),
        ('Correct no-evidence / negative recent queries', f"{search['correct_no_evidence']} / {search['negative_queries']}"),
        ('Human-judged answers', show(answers['human_judged'])),
        ('Accuracy among judged correct/incorrect answers', show(answers['accuracy_among_judged_answers'])),
        ('Feedback respondents', show(feedback['testers'])),
        ('Mean feedback rating / 5', show(feedback['mean_rating_out_of_five'])),
    ]
    label = summary['dataset_label'].replace('|', '\\|').replace('\n', ' ')
    return '# WorldLens evaluation\n\n' + label + '\n\n' + summary['scope'] + '\n\n| Measure | Result |\n|---|---|\n' + ''.join(
        f'| {name} | {value} |\n' for name, value in rows) + '\n' + timing['meaning'] + '\n\n' + ocr['normalization'] + '\n\n' + search['meaning'] + '\n\n' + answers['meaning'] + '\n\n' + feedback['meaning'] + '\n'


def entry():
    try:
        main()
    except (OSError, ValueError, httpx.HTTPError) as error:
        sys.exit(f'Evaluation not completed: {error}')


if __name__ == '__main__':
    entry()
