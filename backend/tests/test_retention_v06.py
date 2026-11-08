"""Retention remains independent of inference and late network responses."""

import asyncio
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import TOKEN, TestRedactor, allowed_session, submit
from fastapi.testclient import TestClient
from test_api import complete

from app.main import create_app
from app.models import Analysis, PendingDeletion, Question, utcnow
from app.schemas import SceneResult
from app.worker import cleanup, process_one, run_cleanup


async def eventually(predicate):
    async with asyncio.timeout(3):
        while not await asyncio.to_thread(predicate):
            await asyncio.sleep(0.01)


def test_expiry_contract_and_server_clock(env, image_bytes):
    app, client, cfg = env
    response = submit(client, image_bytes)
    frame = response.json()
    expiry = datetime.fromisoformat(frame["expires_at"])
    server = datetime.fromisoformat(response.headers["X-Server-Time"])
    assert expiry.tzinfo == timezone.utc and server.tzinfo == timezone.utc
    assert 0 < (expiry - server).total_seconds() <= cfg.capture_retention_minutes * 60
    assert response.headers["cache-control"] == "no-store"
    history = client.get(f'/history?session_id={frame["session_id"]}&recent=true').json()["items"]
    assert history[0]["expires_at"] == frame["expires_at"]
    assert client.get('/analyses/' + frame["id"]).json()["expires_at"] == frame["expires_at"]
    complete(app)
    saved = client.patch('/analyses/' + frame["id"], json={"saved": True}).json()
    assert saved["expires_at"] == frame["expires_at"]


@pytest.mark.parametrize("with_source", [False, True])
def test_speech_payload_has_bounded_expiry_and_saved_language(env, image_bytes, with_source):
    app, client, _ = env
    session = allowed_session(client)
    body = {"session_id": session, "question": "Where is the cup?", "language": "fr"}
    if with_source:
        frame = submit(client, image_bytes, session_id=session).json()
        complete(app)
        body = {"analysis_id": frame["id"], "question": "What is visible?", "language": "fr"}
    answer = client.post('/questions', json=body).json()
    response = client.post('/speech-text', json={"question_id": answer["id"], "language": "en"})
    assert response.status_code == 200
    assert response.json()["language"] == "fr"
    assert response.json()["expires_at"] == answer["expires_at"]
    if with_source:
        shortened = utcnow() + timedelta(seconds=5)
        with app.state.factory.begin() as db:
            db.get(Analysis, frame["id"]).expires_at = shortened
        spoken = client.post('/speech-text', json={"question_id": answer["id"]}).json()
        assert datetime.fromisoformat(spoken["expires_at"]).replace(tzinfo=None) == shortened
        scene = client.post('/speech-text', json={"analysis_id": frame["id"]}).json()
        assert scene["expires_at"] == spoken["expires_at"]


async def test_cleanup_runs_while_inference_is_blocked_and_late_result_cannot_return(env, image_bytes, monkeypatch):
    app, client, cfg = env
    frame = submit(client, image_bytes).json()
    entered, release = asyncio.Event(), asyncio.Event()

    async def blocked(*args):
        entered.set()
        await release.wait()
        return SceneResult(description="Late result must be discarded")

    monkeypatch.setattr(app.state.provider, "analyze", blocked)
    work = asyncio.create_task(process_one(app.state.factory, cfg, app.state.provider, app.state.audit))
    retention = None
    try:
        await asyncio.wait_for(entered.wait(), 2)
        with app.state.factory.begin() as db:
            db.get(Analysis, frame["id"]).expires_at = utcnow() - timedelta(seconds=1)
        retention = asyncio.create_task(run_cleanup(app.state.factory, cfg, interval_seconds=0.01))

        def gone():
            with app.state.factory() as db:
                return db.get(Analysis, frame["id"]) is None

        await eventually(gone)
        await eventually(lambda: not (cfg.media_dir / (frame["id"] + '.jpg')).exists())
        assert not work.done()
        assert client.get('/analyses/' + frame["id"]).status_code == 404
        release.set()
        assert await asyncio.wait_for(work, 2)
        assert gone()
        logs = [json.loads(line) for line in (cfg.audit_dir / "audit.jsonl").read_text().splitlines()]
        assert any(row["event"] == "analysis_finished" and row["outcome"] == "discarded" for row in logs)
    finally:
        release.set()
        await work
        if retention:
            retention.cancel()
            with pytest.raises(asyncio.CancelledError):
                await retention


async def test_cleanup_retries_after_a_failed_sweep(env, monkeypatch):
    app, _, cfg = env
    retried = threading.Event()
    calls = []

    def flaky(*args):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("temporary database failure")
        retried.set()

    monkeypatch.setattr("app.worker.cleanup", flaky)
    task = asyncio.create_task(run_cleanup(app.state.factory, cfg, app.state.audit, interval_seconds=60, retry_seconds=0.01))
    try:
        assert await asyncio.to_thread(retried.wait, 2)
        assert len(calls) == 2
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    logs = [json.loads(line) for line in (cfg.audit_dir / 'audit.jsonl').read_text().splitlines()]
    assert any(row["event"] == "retention_cleanup_failed" for row in logs)


async def test_cleanup_cancellation_drains_current_thread_before_shutdown(env, monkeypatch):
    app, _, cfg = env
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()

    def blocked(*args):
        entered.set()
        release.wait(3)
        finished.set()

    monkeypatch.setattr("app.worker.cleanup", blocked)
    task = asyncio.create_task(run_cleanup(app.state.factory, cfg))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
        task.cancel()
        await asyncio.sleep(0.01)
        assert not task.done() and not finished.is_set()
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert finished.is_set()


async def test_locked_file_stays_in_durable_retry_queue_until_a_later_sweep(env, image_bytes, monkeypatch):
    app, client, cfg = env
    frame = submit(client, image_bytes).json()
    path = cfg.media_dir / (frame["id"] + '.jpg')
    with app.state.factory.begin() as db:
        db.get(Analysis, frame["id"]).expires_at = utcnow() - timedelta(seconds=1)
    locked = threading.Event()
    locked.set()
    unlink = Path.unlink

    def windows_lock(self, *args, **kwargs):
        if self == path and locked.is_set():
            raise PermissionError("simulated Windows file lock")
        return unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, 'unlink', windows_lock)

    def pending():
        with app.state.factory() as db:
            return db.get(PendingDeletion, path.name) is not None

    task = asyncio.create_task(run_cleanup(app.state.factory, cfg, app.state.audit, interval_seconds=0.01))
    try:
        await eventually(pending)
        assert path.exists()
        assert client.get('/analyses/' + frame["id"] + '/image').status_code == 404
        locked.clear()
        await eventually(lambda: not pending())
        assert not path.exists()
    finally:
        locked.clear()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


def test_retention_starts_even_when_inference_worker_is_disabled(env):
    _, _, cfg = env
    app = create_app(cfg.model_copy(update={"audit_dir": cfg.audit_dir / 'retention'}), start_worker=False, redactor=TestRedactor())
    # Seed an expired question before startup. The independent supervisor must clear it.
    with app.state.factory.begin() as db:
        from app.models import CaptureSession
        session = CaptureSession(consent='allowed')
        db.add(session)
        db.flush()
        question = Question(session_id=session.id, question='old', answer='old', language='en',
                            outcome='no_evidence', expires_at=utcnow() - timedelta(seconds=1))
        db.add(question)
        db.flush()
        question_id = question.id
    with TestClient(app, headers={"Authorization": "Bearer " + TOKEN}) as client:
        for _ in range(100):
            with app.state.factory() as db:
                if db.get(Question, question_id) is None:
                    break
            client.get('/health')
        else:
            pytest.fail('Independent retention task did not run')


def test_cleanup_audit_has_numeric_timings_without_content(env):
    app, _, cfg = env
    cleanup(app.state.factory, cfg, app.state.audit)
    rows = [json.loads(line) for line in (cfg.audit_dir / 'audit.jsonl').read_text().splitlines()]
    entry = next(row for row in rows if row['event'] == 'retention_cleanup')
    assert entry['duration_ms'] >= 0 and entry['count'] == 0
    assert set(entry) == {'event', 'timestamp', 'duration_ms', 'count', 'outcome'}
