import asyncio
import hashlib
import threading
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from PIL import Image

from app.answer_policy import PIPELINE_REVISION
from app.local_models import LocalModels
from app.models import utcnow
from app.providers import ProviderError
from app.schemas import OcrRegion
from app.telemetry import ModelTelemetry


@pytest.fixture
def models(tmp_path, monkeypatch):
    value = LocalModels(SimpleNamespace(ai_mode="local", model_cache=tmp_path, inference_threads=2))
    monkeypatch.setattr(value, "translate", lambda text, *_: text)
    yield value
    value.pool.shutdown(wait=True)


async def test_interactive_reservation_runs_before_queued_background_and_preserves_gap(models):
    started, release = threading.Event(), threading.Event()
    order = []

    def first():
        started.set()
        release.wait(3)
        order.append("running background finished")

    active = asyncio.create_task(models.run(first))
    assert await asyncio.to_thread(started.wait, 2)
    background = asyncio.create_task(models.run(lambda: order.append("next background")))
    try:
        async with models.interactive():
            interactive = asyncio.create_task(models.run(lambda: order.append("query"), priority=0))
            release.set()
            await active
            await interactive
            await asyncio.sleep(0.01)  # Simulate database retrieval between local operations.
            assert not background.done()
            await models.run(lambda: order.append("answer"), priority=0)
        await background
    finally:
        release.set()
        await active
    assert order == ["running background finished", "query", "answer", "next background"]


async def test_repeated_cancellation_does_not_release_gate_while_cpu_thread_runs(models):
    started, release = threading.Event(), threading.Event()
    active = asyncio.create_task(models.run(lambda: (started.set(), release.wait(3))))
    assert await asyncio.to_thread(started.wait, 2)
    following = asyncio.create_task(models.run(lambda: "next", priority=0))
    try:
        active.cancel()
        await asyncio.sleep(0.01)
        active.cancel()
        await asyncio.sleep(0.01)
        assert not active.done() and not following.done() and models.gate.active
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await active
        assert await following == "next"
    assert not models.gate.active and not models.gate.waiters


async def test_cancelled_waiter_and_failed_reservation_do_not_block_future_work(models):
    with pytest.raises(RuntimeError):
        async with models.interactive():
            task = asyncio.create_task(models.run(lambda: pytest.fail("background entered")))
            await asyncio.sleep(0.01)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            raise RuntimeError("request ended")
    assert await asyncio.wait_for(models.run(lambda: 42), 1) == 42
    assert not models.gate.reservations and not models.gate.waiters


def snapshot(path):
    region = OcrRegion(
        text="OPEN", score=0.99, box=[[0, 0], [20, 0], [20, 10], [0, 10]], engine_version="test-version"
    )
    return {
        "path": path,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "expires_at": utcnow() + timedelta(minutes=1),
        "pipeline_revision": PIPELINE_REVISION,
        "evidence": [region.model_dump()],
    }


def test_repeated_questions_reuse_verified_ocr_without_creating_a_second_cache(models, tmp_path, monkeypatch):
    path = tmp_path / "protected.png"
    Image.new("RGB", (40, 30), "white").save(path)
    value = snapshot(path)
    monkeypatch.setattr("app.local_models.version", lambda _: "test-version")
    monkeypatch.setattr(models, "_ocr", lambda *_: pytest.fail("OCR ran again"))
    for _ in range(3):
        assert "OPEN" in models._answer(path, "Read the label", "en", source_loader=lambda: value)
    assert not hasattr(models, "ocr_cache")


@pytest.mark.parametrize("mismatch", ["pipeline", "version", "engine", "empty", "score", "bad-region"])
def test_unverified_ocr_falls_back_to_current_engine(models, tmp_path, monkeypatch, mismatch):
    path = tmp_path / "protected.png"
    Image.new("RGB", (40, 30), "white").save(path)
    value = snapshot(path)
    monkeypatch.setattr("app.local_models.version", lambda _: "test-version")
    if mismatch == "pipeline":
        value["pipeline_revision"] = "old"
    elif mismatch == "version":
        value["evidence"][0]["engine_version"] = "old"
    elif mismatch == "engine":
        value["evidence"][0]["engine"] = "other"
    elif mismatch == "empty":
        value["evidence"] = []
    elif mismatch == "score":
        value["evidence"][0]["score"] = 0.1
    else:
        value["evidence"][0]["box"] = []
    calls = []
    monkeypatch.setattr(models, "_ocr", lambda *_: calls.append(1) or [])
    assert "OPEN" not in models._answer(path, "Read the label", "en", source_loader=lambda: value)
    assert calls == [1]


@pytest.mark.parametrize("change", ["expiry", "bytes"])
def test_expired_or_changed_source_cannot_supply_cached_text(models, tmp_path, monkeypatch, change):
    path = tmp_path / "protected.png"
    Image.new("RGB", (40, 30), "white").save(path)
    value = snapshot(path)
    if change == "expiry":
        value["expires_at"] = utcnow() - timedelta(seconds=1)
    else:
        path.write_bytes(b"changed")
    monkeypatch.setattr(models, "_ocr", lambda *_: pytest.fail("Unverified pixels reached OCR"))
    with pytest.raises(HTTPException if change == "expiry" else ProviderError):
        models._answer(path, "Read the label", "en", source_loader=lambda: value)


async def test_source_permission_is_checked_after_waiting_for_inference(models):
    entered, release = threading.Event(), threading.Event()
    blocked = asyncio.create_task(models.run(lambda: (entered.set(), release.wait(3))))
    assert await asyncio.to_thread(entered.wait, 2)
    checked = []

    def revoked():
        checked.append(1)
        raise HTTPException(403, "Revoked while waiting")

    waiting = asyncio.create_task(models.answer(None, "Read the label", "en", revoked))
    try:
        await asyncio.sleep(0.01)
        assert not checked
        release.set()
        await blocked
        with pytest.raises(HTTPException) as error:
            await waiting
        assert error.value.status_code == 403 and checked == [1]
    finally:
        release.set()
        await blocked


def test_telemetry_exposes_only_stage_state_and_numeric_duration():
    metrics = ModelTelemetry()
    events = []
    metrics.observer = lambda name, **fields: events.append((name, fields))
    with metrics.measure("vision", cold=True):
        assert metrics.snapshot()["vision"]["state"] == "loading"
    assert metrics.snapshot()["vision"]["state"] == "ready"
    assert events[0][1]["phase"] == "cold" and events[0][1]["duration_ms"] >= 0
    with pytest.raises(ValueError):
        with metrics.measure("ocr"):
            raise ValueError("PRIVATE OCR CONTENT")
    assert metrics.snapshot()["ocr"]["state"] == "error"
    assert "PRIVATE" not in str(events) + str(metrics.snapshot())


def test_noop_translation_does_not_count_as_model_inference(tmp_path):
    value = LocalModels(SimpleNamespace(ai_mode="local", model_cache=tmp_path, inference_threads=2))
    try:
        assert value.translate("hello", "en", "en") == "hello"
        assert value.translate("", "fr", "en") == ""
        assert value.telemetry.snapshot() == {}
    finally:
        value.pool.shutdown(wait=True)


async def test_observer_failure_does_not_leak_inference_gate(models):
    def failed(*args, **kwargs):
        raise OSError("audit unavailable")

    models.telemetry.observer = failed
    assert await models.run(lambda: 1) == 1
    assert await models.run(lambda: 2) == 2
