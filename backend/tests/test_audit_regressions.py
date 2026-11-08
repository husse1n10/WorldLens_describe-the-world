import asyncio
import io
import json
import os
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from conftest import TOKEN, TestRedactor, allowed_session, submit
from sqlalchemy import func, select
from test_api import complete

from app import main
from app.models import Analysis, CaptureSession, utcnow
from app.privacy import RedactedFrame
from app.providers import ProviderError
from app.repository import enqueue
from app.schemas import SceneResult
from app.worker import cleanup, process_one


@pytest.mark.parametrize("auth", [b"", b"Basic abc", b"Bearer wrong", b"Bearer \xff"])
def test_auth_before_body_parsing(env, auth):
    r = env[1].post("/analyses", content=b"bad", headers={"authorization": auth, "content-length": "9000000"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


def test_chunked_body_limit(env):
    r = env[1].post(
        "/questions", content=iter([b"x" * 1024 * 1024] * 8), headers={"Content-Type": "application/json"}
    )
    assert r.status_code == 413


@pytest.mark.parametrize("q", ["limit=0", "limit=101", "offset=-1", "q=" + "a" * 201])
def test_history_bounds(env, q):
    assert env[1].get("/history?" + q).status_code == 422


@pytest.mark.parametrize(
    "when",
    [
        datetime.now().isoformat(),
        (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(),
        (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
    ],
)
def test_clock_validation(env, image_bytes, when):
    _, c, cfg = env
    r = c.post(
        "/analyses",
        data={
            "session_id": allowed_session(c),
            "request_id": str(uuid4()),
            "sequence": 0,
            "captured_at": when,
        },
        files={"image": ("image.jpg", image_bytes)},
    )
    assert r.status_code == 422 and not list(cfg.media_dir.glob("*.jpg"))


def test_missing_session_has_no_file_leak(env, image_bytes):
    _, c, cfg = env
    assert submit(c, image_bytes, str(uuid4())).status_code == 404 and not list(cfg.media_dir.glob("*.jpg"))


def test_concurrent_global_queue_bound(env, image_bytes):
    app, _, cfg = env
    with app.state.factory.begin() as db:
        sessions = [CaptureSession(consent="allowed") for _ in range(12)]
        db.add_all(sessions)
        db.flush()
        ids = [s.id for s in sessions]

    def add(identifier):
        from fastapi import HTTPException

        try:
            enqueue(app.state.factory, cfg, identifier, uuid4(), 1, utcnow(), RedactedFrame(image_bytes, 0))
            return 202
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(max_workers=12) as pool:
        codes = list(pool.map(add, ids))
    assert codes.count(202) == 8 and codes.count(429) == 4
    with app.state.factory() as db:
        assert db.scalar(select(func.count()).select_from(Analysis)) == 8
    assert len(list(cfg.media_dir.glob("*.jpg"))) == 8


def test_concurrent_duplicate_has_one_row_and_file(env, image_bytes):
    app, c, cfg = env
    session, request = allowed_session(c), uuid4()

    def add(_):
        return enqueue(app.state.factory, cfg, session, request, 1, utcnow(), RedactedFrame(image_bytes, 0))[
            "id"
        ]

    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(add, range(6)))
    assert len(set(ids)) == 1 and len(list(cfg.media_dir.glob("*.jpg"))) == 1


def test_queue_expiry_and_model_change(env, image_bytes):
    app, c, cfg = env
    first = submit(c, image_bytes).json()["id"]
    with app.state.factory.begin() as db:
        db.get(Analysis, first).created_at = utcnow() - timedelta(minutes=4)
    assert complete(app)
    failed = c.get("/analyses/" + first).json()
    assert failed["status"] == "failed" and failed["completed_at"]
    second = submit(c, image_bytes).json()["id"]
    cfg.vlm_revision = "new-revision"
    assert complete(app)
    assert "configuration changed" in c.get("/analyses/" + second).json()["error"]


def test_question_rejects_blank_and_model_change(env, image_bytes):
    app, c, cfg = env
    identifier = submit(c, image_bytes).json()["id"]
    complete(app)
    assert c.post("/questions", json={"analysis_id": identifier, "question": "   "}).status_code == 422
    cfg.vlm_revision = "new"
    assert c.post("/questions", json={"analysis_id": identifier, "question": "What?"}).status_code == 409


def test_provider_failure_is_not_empty_success(env, image_bytes):
    app, c, cfg = env
    identifier = submit(c, image_bytes).json()["id"]

    class Failed:
        async def analyze(self, path, options=None):
            raise ProviderError("The AI service is unavailable or rejected the request.")

    asyncio.run(process_one(app.state.factory, cfg, Failed(), app.state.audit))
    r = c.get("/analyses/" + identifier).json()
    assert r["status"] == "failed" and r["result"] is None
    assert c.patch("/analyses/" + identifier, json={"saved": True}).status_code == 409
    assert submit(c, image_bytes, r["session_id"], sequence=2).status_code == 202


def test_retention_removes_only_old_orphan(env, image_bytes):
    app, c, cfg = env
    identifier = submit(c, image_bytes).json()["id"]
    orphan = cfg.media_dir / "orphan.jpg"
    orphan.write_bytes(image_bytes)
    old = time.time() - 7200
    os.utime(orphan, (old, old))
    recent = cfg.media_dir / "recent.jpg"
    recent.write_bytes(image_bytes)
    cleanup(app.state.factory, cfg)
    assert not orphan.exists() and recent.exists() and (cfg.media_dir / (identifier + ".jpg")).exists()


def wav_bytes():
    o = io.BytesIO()
    with wave.open(o, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        w.writeframes(b"\x00\x00" * 16000)
    return o.getvalue()


def test_truncated_audio(env):
    assert (
        env[1].post("/transcriptions", files={"audio": ("short.wav", wav_bytes()[:-200])}).status_code == 422
    )


def test_voice_and_exact_speech_source(env, image_bytes, monkeypatch):
    app, c, _ = env
    identifier = submit(c, image_bytes).json()["id"]
    complete(app)

    async def transcribe(data, language="en"):
        assert data == wav_bytes()
        return "What does the sign say?"

    async def speak(value, language="en"):
        assert value.startswith("Recorded image.") and "not analyzed" in value
        return b"ID3-test"

    monkeypatch.setattr(app.state.provider, "transcribe", transcribe)
    monkeypatch.setattr(app.state.provider, "speak", speak)
    assert (
        c.post(
            "/transcriptions",
            data={"session_id": allowed_session(c)},
            files={"audio": ("record.wav", wav_bytes())},
        ).json()["text"]
        == "What does the sign say?"
    )
    r = c.post("/speech", json={"analysis_id": identifier})
    assert r.content == b"ID3-test" and r.headers["cache-control"] == "no-store"
    assert c.post("/speech", json={"analysis_id": identifier, "question_id": str(uuid4())}).status_code == 422


def test_audit_excludes_private_content(env, image_bytes):
    app, c, cfg = env
    identifier = submit(c, image_bytes).json()["id"]
    asyncio.run(process_one(app.state.factory, cfg, app.state.provider, app.state.audit))
    r = c.get("/analyses/" + identifier)
    c.get("/history?q=PRIVATE_SEARCH_TEXT")
    c.post("/questions", json={"analysis_id": identifier, "question": "PRIVATE_QUESTION_TEXT"})
    c.get("/private-url-token", headers={"Authorization": "Bearer private-header-token"})
    value = (cfg.audit_dir / "audit.jsonl").read_text()
    for private in [
        TOKEN,
        "PRIVATE_SEARCH_TEXT",
        "PRIVATE_QUESTION_TEXT",
        "private-url-token",
        "private-header-token",
    ]:
        assert private not in value
    rows = [json.loads(line) for line in value.splitlines()]
    assert any(r["event"] == "analysis_finished" for r in rows)
    assert any(r.get("route") == "/analyses/{identifier}" for r in rows)
    assert any(v.get("request_id") == r.headers["x-request-id"] for v in rows)


@pytest.mark.asyncio
async def test_upload_does_not_block_health(env, image_bytes, monkeypatch):
    from threading import Event

    app, c, _ = env
    entered, release = Event(), Event()
    real = main.enqueue

    def slow(*args):
        entered.set()
        assert release.wait(3)
        return real(*args)

    monkeypatch.setattr(main, "enqueue", slow)
    session = allowed_session(c)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearer " + TOKEN},
    ) as ac:
        task = asyncio.create_task(
            ac.post(
                "/analyses",
                data={
                    "session_id": session,
                    "request_id": str(uuid4()),
                    "sequence": 1,
                    "captured_at": datetime.now(timezone.utc).isoformat(),
                },
                files={"image": ("image.jpg", image_bytes)},
            )
        )
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            health = await asyncio.wait_for(ac.get("/health"), 1)
            assert health.status_code == 200 and not task.done()
        finally:
            release.set()
        assert (await task).status_code == 202


def test_remote_result_and_search_meaning(env, image_bytes, monkeypatch):
    app, c, cfg = env
    cfg.ai_mode, cfg.vlm_model = "remote", "test-model"
    identifier = submit(c, image_bytes).json()["id"]

    async def analyze(path, options=None):
        assert path.read_bytes()
        return SceneResult(
            description="A hallway",
            objects=[{"label": "door", "detail": "striped"}],
            readable_text=["PRIVATE"],
            signs=[
                {
                    "text": "PRIVATE",
                    "meaning": "restricted staff area",
                    "restriction": True,
                    "uncertain": False,
                }
            ],
            limitations=["One frame"],
        )

    monkeypatch.setattr(app.state.provider, "analyze", analyze)
    complete(app)
    result = c.get("/analyses/" + identifier).json()["result"]
    assert result["objects"][0]["label"] == "door" and len(result["alerts"]) == 1
    c.patch("/analyses/" + identifier, json={"saved": True})
    assert (
        len(c.get("/history?q=staff").json()["items"]) == 1
        and len(c.get("/history?q=striped").json()["items"]) == 1
    )


def test_background_worker_lifespan(env, image_bytes):
    from fastapi.testclient import TestClient

    from app.main import create_app

    _, _, cfg = env
    cfg = cfg.model_copy(update={"audit_dir": cfg.audit_dir / "worker"})
    app = create_app(cfg, start_worker=True, redactor=TestRedactor())
    with TestClient(app) as c:
        c.headers["Authorization"] = "Bearer " + TOKEN
        r = submit(c, image_bytes)
        assert r.status_code == 202
        identifier = r.json()["id"]
        for _ in range(100):
            result = c.get("/analyses/" + identifier).json()
            if result["status"] == "completed":
                break
            time.sleep(0.02)
        assert result["status"] == "completed" and result["mode"] == "demo"
    logs = [json.loads(line) for line in (cfg.audit_dir / "audit.jsonl").read_text().splitlines()]
    assert any(r["event"] == "analysis_finished" and r["outcome"] == "completed" for r in logs)


def test_audit_rotation_and_field_allowlist(tmp_path):
    from app.audit import AuditLog

    audit = AuditLog(tmp_path)
    audit.handler.maxBytes, audit.handler.backupCount = 300, 2
    for _ in range(20):
        audit.event("http_request", request_id=str(uuid4()), status=200, route="/status")
    with pytest.raises(ValueError):
        audit.event("http_request", token="must-never-log")
    audit.close()
    assert len(list(tmp_path.glob("audit.jsonl*"))) == 3
    assert all("must-never-log" not in p.read_text() for p in tmp_path.iterdir())
