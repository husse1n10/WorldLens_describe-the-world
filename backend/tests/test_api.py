import asyncio
from datetime import timedelta
from uuid import uuid4

from conftest import submit
from sqlalchemy import select

from app.models import Analysis, Question, utcnow
from app.worker import cleanup, process_one


def complete(app):
    return asyncio.run(process_one(app.state.factory, app.state.settings, app.state.provider))


def test_auth_and_status(env):
    _, client, _ = env
    assert client.get("/health", headers={"Authorization": ""}).status_code == 200
    assert client.get("/history", headers={"Authorization": ""}).status_code == 401
    assert client.get("/status").json()["mode"] == "demo"
    assert "token" not in client.get("/status").text.lower()


def test_capture_save_search_question_and_delete(env, image_bytes):
    app, client, cfg = env
    response = submit(client, image_bytes)
    assert response.status_code == 202
    identifier = response.json()["id"]
    assert complete(app)
    job = client.get("/analyses/" + identifier).json()
    assert job["status"] == "completed"
    assert "not analyzed" in job["result"]["description"] and job["result"]["alerts"] == []
    assert client.get("/history").json()["items"] == []
    assert client.patch("/analyses/" + identifier, json={"saved": True}).status_code == 200
    assert len(client.get("/history?q=uploaded").json()["items"]) == 1
    assert client.get("/history?q=%25").json()["items"] == []
    answer = client.post("/questions", json={"analysis_id": identifier, "question": "What is here?"})
    assert answer.status_code == 200 and "DEMO" in answer.json()["answer"]
    image = client.get("/analyses/" + identifier + "/image")
    assert image.status_code == 200 and image.headers["cache-control"] == "no-store"
    assert list(cfg.media_dir.iterdir()) == [cfg.media_dir / (identifier + ".jpg")]
    assert client.delete("/analyses/" + identifier).status_code == 204
    assert client.get("/analyses/" + identifier).status_code == 404
    assert not list(cfg.media_dir.iterdir())
    with app.state.factory() as db:
        assert list(db.scalars(select(Question))) == []


def test_idempotency_and_one_active_job(env, image_bytes):
    app, client, _ = env
    session = client.post("/sessions").json()["id"]
    request = str(uuid4())
    first = submit(client, image_bytes, session, request)
    assert submit(client, image_bytes, session, request).json()["id"] == first.json()["id"]
    assert submit(client, image_bytes, session, request, 2).status_code == 409
    assert submit(client, image_bytes, session).status_code == 409
    assert client.delete("/analyses/" + first.json()["id"]).status_code == 409
    assert complete(app)
    assert submit(client, image_bytes, session, sequence=2).status_code == 202


def test_invalid_and_oversize_images(env):
    _, client, cfg = env
    assert submit(client, b"not an image").status_code == 422
    assert submit(client, b"x" * (8 * 1024 * 1024)).status_code == 413
    assert not list(cfg.media_dir.iterdir())


def test_expiry_removes_saved_captures_too(env, image_bytes):
    app, client, cfg = env
    temporary = submit(client, image_bytes).json()["id"]
    complete(app)
    saved = submit(client, image_bytes).json()["id"]
    complete(app)
    client.patch("/analyses/" + saved, json={"saved": True})
    with app.state.factory.begin() as db:
        for row in db.scalars(select(Analysis)):
            row.expires_at = utcnow() - timedelta(seconds=1)
    cleanup(app.state.factory, cfg)
    assert client.get("/analyses/" + temporary).status_code == 404
    assert client.get("/analyses/" + saved).status_code == 404
    assert len(list(cfg.media_dir.iterdir())) == 0


def test_recover_interrupted_job(env, image_bytes):
    app, client, _ = env
    identifier = submit(client, image_bytes).json()["id"]
    with app.state.factory.begin() as db:
        job = db.get(Analysis, identifier)
        job.status, job.lease_until = "running", utcnow() - timedelta(seconds=1)
    assert not complete(app)
    job = client.get("/analyses/" + identifier).json()
    assert job["status"] == "failed" and "interrupted" in job["error"]
    assert submit(client, image_bytes, job["session_id"], sequence=2).status_code == 202


def test_voice_errors_are_explicit(env, image_bytes):
    app, client, _ = env
    identifier = submit(client, image_bytes).json()["id"]
    complete(app)
    assert client.post("/speech", json={"analysis_id": identifier}).status_code == 503
    assert client.post("/speech", json={}).status_code == 422
    assert client.post("/transcriptions", files={"audio": ("bad.wav", b"bad")}).status_code == 422
