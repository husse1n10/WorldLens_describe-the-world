"""Content-free stage timings and readiness; never record model inputs/outputs."""

import threading
import time
from contextlib import contextmanager, suppress
from functools import wraps

STAGES = {'ocr', 'vision', 'objects', 'embedding', 'translation', 'transcription', 'queue', 'retrieval'}


class ModelTelemetry:
    def __init__(self):
        self.lock = threading.Lock()
        self.stages = {}
        self.observer = None

    @contextmanager
    def measure(self, stage, cold=False):
        if stage not in STAGES:
            raise ValueError('Unknown inference stage')
        started = time.perf_counter()
        with self.lock:
            self.stages[stage] = {'state': 'loading' if cold else 'busy', 'last_duration_ms': None}
        outcome = 'completed'
        try:
            yield
        except BaseException:
            outcome = 'failed'
            raise
        finally:
            duration = round((time.perf_counter() - started) * 1000)
            with self.lock:
                self.stages[stage] = {'state': 'ready' if outcome == 'completed' else 'error',
                                      'last_duration_ms': duration}
            if self.observer:
                with suppress(Exception):
                    self.observer('inference_stage', stage=stage, phase='cold' if cold else 'warm',
                                  duration_ms=duration, outcome=outcome)

    def snapshot(self):
        with self.lock:
            return {stage: dict(value) for stage, value in self.stages.items()}


def measured(stage, cold=lambda *args, **kwargs: False):
    def decorate(function):
        @wraps(function)
        def run(self, *args, **kwargs):
            with self.telemetry.measure(stage, cold=bool(cold(self, *args, **kwargs))):
                return function(self, *args, **kwargs)
        return run
    return decorate
