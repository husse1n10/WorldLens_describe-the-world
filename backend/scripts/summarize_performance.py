"""Summarize existing local audit timings, without exporting request content or IDs.

This observes the workload already run. Local stage samples distinguish first
load calls from warm calls; cold samples include inference and loading together.
Nested stages overlap. It does not run models, benchmark a device, measure RAM,
or measure accuracy. Older logs have request totals but no stage samples.
"""

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

ROUTES = {
    '/questions': 'Question request (includes retrieval and queueing)',
    '/transcriptions': 'Voice transcription request',
    '/analyses': 'Frame admission (not background inference)',
    '/speech-text': 'Validated text for speech (not audio playback)',
}


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def distribution(values):
    ordered = sorted(values)
    if not ordered:
        return {'samples': 0, 'median_ms': None, 'p95_ms': None, 'max_ms': None}
    return {'samples': len(ordered), 'median_ms': round(statistics.median(ordered), 2),
            'p95_ms': round(ordered[math.ceil(len(ordered) * 0.95) - 1], 2),
            'max_ms': round(ordered[-1], 2)}


def summarize(lines):
    samples = defaultdict(list)
    stages = defaultdict(list)
    ocr_reuse = 0
    failed_sweeps = removed_frames = pending_observations = max_pending = malformed = 0
    for line in lines:
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError('not an event')
        except (ValueError, TypeError):
            malformed += 1
            continue
        event, duration = row.get('event'), row.get('duration_ms')
        if event == 'http_request':
            route, status = row.get('route'), row.get('status')
            if isinstance(route, str) and route in ROUTES and row.get('method') == 'POST' and type(status) is int and number(duration):
                samples[(route, 'success' if 200 <= status < 300 else 'error')].append(duration)
        elif event == 'analysis_finished' and number(duration):
            if row.get('outcome') in ('completed', 'failed', 'discarded'):
                samples[('background_analysis', row['outcome'])].append(duration)
        elif event == 'retention_cleanup':
            if number(duration):
                samples[('retention', 'sweep')].append(duration)
            count = row.get('count')
            if type(count) is int and count >= 0:
                removed_frames += count
        elif event == 'retention_cleanup_failed':
            failed_sweeps += 1
        elif event == 'retention_delete_pending':
            count = row.get('count')
            if type(count) is int and count >= 0:
                pending_observations += 1
                max_pending = max(max_pending, count)
        elif event == 'inference_stage' and number(duration):
            stage, phase, outcome = row.get('stage'), row.get('phase'), row.get('outcome')
            if stage in ('ocr', 'vision', 'objects', 'embedding', 'translation', 'transcription', 'queue', 'retrieval') and phase in ('cold', 'warm') and outcome in ('completed', 'failed'):
                stages[(stage, phase, outcome)].append(duration)
        elif event == 'ocr_reused' and row.get('outcome') == 'verified':
            ocr_reuse += 1
    return {
        'format_version': 1,
        'scope': 'Observed server timings only; not an accuracy or device benchmark. Request totals mix cold/warm calls; model stages separate them.',
        'model_stages': [{'stage': stage, 'phase': phase, 'outcome': outcome, **distribution(values)}
                         for (stage, phase, outcome), values in sorted(stages.items())],
        'verified_ocr_reuse_count': ocr_reuse,
        'percentile': 'Nearest-rank p95; small samples do not establish a performance guarantee.',
        'requests': [{'route': route, 'meaning': meaning,
                      'success': distribution(samples[(route, 'success')]),
                      'error': distribution(samples[(route, 'error')])} for route, meaning in ROUTES.items()],
        'background_analysis': {
            'meaning': 'After claim through analysis, embedding and save; excludes queue wait. Interrupted calls are not samples.',
            'completed': distribution(samples[('background_analysis', 'completed')]),
            'failed': distribution(samples[('background_analysis', 'failed')]),
            'discarded': distribution(samples[('background_analysis', 'discarded')]),
        },
        'retention': {
            'sweep': distribution(samples[('retention', 'sweep')]),
            'failed_sweeps': failed_sweeps, 'removed_frame_rows': removed_frames,
            'pending_file_observations': pending_observations, 'max_pending_files_observed': max_pending,
            'meaning': 'Pending counts are observations, not unique files or proof of final physical deletion.',
        },
        'malformed_lines_ignored': malformed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log-dir', type=Path, default=Path('logs'))
    args = parser.parse_args()
    files = sorted(path for path in args.log_dir.glob('audit.jsonl*')
                   if path.is_file() and (path.name == 'audit.jsonl' or path.suffix[1:].isdigit()))
    if not files:
        parser.error('No audit logs found. Run a consented test session, then use the correct --log-dir.')

    def lines():
        for path in files:
            with path.open(encoding='utf-8', errors='replace') as stream:
                yield from stream

    print(json.dumps(summarize(lines()), indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
