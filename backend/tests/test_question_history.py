"""F03: persist honest no-evidence answers without inventing source frames."""

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from conftest import TOKEN, allowed_session, submit
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_api import complete

from app.consent import revoke
from app.main import create_app
from app.models import Analysis, Question, utcnow
from app.worker import cleanup


def ask_without_source(client, session, language="en"):
    return client.post(
        "/questions",
        json={"session_id": session, "question": "Where is the red cup?", "language": language},
    )


@pytest.mark.parametrize("language", ["en", "fr"])
def test_no_evidence_is_persisted_and_survives_app_restart(env, language):
    app, client, cfg = env
    session = allowed_session(client)
    response = ask_without_source(client, session, language)
    assert response.status_code == 200
    answer = response.json()
    history = client.get(f"/sessions/{session}/questions").json()["items"]
    assert len(history) == 1
    assert history[0]["id"] == answer["id"]
    assert str(UUID(answer["id"])) == answer["id"]
    assert answer["analysis_id"] is None and answer["sources"] == []
    assert answer["outcome"] == "no_evidence"
    assert answer["language"] == language and answer["session_id"] == session
    assert history[0]["sources"] == [] and history[0]["language"] == language
    assert history[0]["answer"] == answer["answer"]
    assert not list(cfg.media_dir.iterdir())
    with app.state.factory() as db:
        assert db.scalar(select(func.count()).select_from(Analysis)) == 0
        stored = db.get(Question, answer["id"])
        assert stored.session_id == session and stored.analysis_id is None
    # A new application/engine has no access to the previous in-memory answer.
    restarted = create_app(cfg, start_worker=False)
    with TestClient(restarted, headers={"Authorization": "Bearer " + TOKEN}) as second:
        again = second.get(f"/sessions/{session}/questions").json()["items"]
        assert again == history
        spoken = second.post("/speech-text", json={"question_id": answer["id"], "language": language})
        assert spoken.status_code == 200
        assert spoken.json()["text"] == answer["answer"]


def test_no_evidence_has_its_own_expiry_even_when_session_has_no_frames(env):
    app, client, cfg = env
    cfg.capture_retention_minutes = 1
    session = allowed_session(client)
    answer = ask_without_source(client, session).json()
    created = datetime.fromisoformat(answer["created_at"])
    expires = datetime.fromisoformat(answer["expires_at"])
    assert expires - created == timedelta(minutes=1)
    assert created.tzinfo == timezone.utc
    with app.state.factory.begin() as db:
        db.get(Question, answer["id"]).expires_at = utcnow() - timedelta(seconds=1)
    assert client.get(f"/sessions/{session}/questions").json()["items"] == []
    assert client.post("/speech-text", json={"question_id": answer["id"]}).status_code == 404
    cleanup(app.state.factory, cfg)
    with app.state.factory() as db:
        assert db.get(Question, answer["id"]) is None


def test_no_evidence_is_scoped_and_revoke_deletes_only_its_session(env):
    app, client, _ = env
    first, second = allowed_session(client), allowed_session(client)
    a = ask_without_source(client, first).json()
    b = ask_without_source(client, second).json()
    assert a["id"] != b["id"]
    assert [q["id"] for q in client.get(f"/sessions/{first}/questions").json()["items"]] == [a["id"]]
    assert client.delete(f"/sessions/{first}").status_code == 200
    assert client.get(f"/sessions/{first}/questions").status_code == 403
    assert client.post("/speech-text", json={"question_id": a["id"]}).status_code == 404
    with app.state.factory() as db:
        assert db.get(Question, a["id"]) is None
        assert db.get(Question, b["id"]) is not None
    assert client.delete(f"/sessions/{first}").status_code == 200


def test_revocation_after_retrieval_prevents_late_no_evidence_save(env, monkeypatch):
    app, client, cfg = env
    session = allowed_session(client)

    def revoked_during_retrieval(*args, **kwargs):
        revoke(app.state.factory, cfg, session)
        return []

    monkeypatch.setattr("app.main.retrieve", revoked_during_retrieval)
    response = ask_without_source(client, session)
    assert response.status_code == 403
    with app.state.factory() as db:
        assert db.scalar(select(func.count()).select_from(Question)) == 0


def test_sourced_and_unsourced_answers_share_history_but_keep_correct_lifetimes(env, image_bytes):
    app, client, _ = env
    frame = submit(client, image_bytes).json()
    complete(app)
    session = frame["session_id"]
    sourced = client.post(
        "/questions", json={"analysis_id": frame["id"], "question": "What is here?", "language": "fr"}
    ).json()
    no_source = ask_without_source(client, session).json()
    history = client.get(f"/sessions/{session}/questions").json()["items"]
    assert [q["id"] for q in history] == [no_source["id"], sourced["id"]]
    assert sourced["outcome"] == "answered" and sourced["language"] == "fr"
    assert sourced["sources"][0]["id"] == frame["id"]
    with app.state.factory() as db:
        assert db.get(Question, sourced["id"]).expires_at == db.get(Analysis, frame["id"]).expires_at
    assert client.delete(f"/analyses/{frame['id']}").status_code == 204
    assert client.post("/speech-text", json={"question_id": sourced["id"]}).status_code == 404
    assert [q["id"] for q in client.get(f"/sessions/{session}/questions").json()["items"]] == [no_source["id"]]
    assert client.delete(f"/sessions/{session}").status_code == 200
    with app.state.factory() as db:
        assert db.scalar(select(func.count()).select_from(Question)) == 0


def test_stopped_session_can_keep_questions_until_expiry(env):
    _, client, _ = env
    session = allowed_session(client)
    assert client.post(f"/sessions/{session}/stop").status_code == 200
    answer = ask_without_source(client, session)
    assert answer.status_code == 200
    assert len(client.get(f"/sessions/{session}/questions").json()["items"]) == 1


def test_unconsented_or_invalid_questions_never_create_history(env):
    app, client, _ = env
    pending = client.post("/sessions").json()["id"]
    assert ask_without_source(client, pending).status_code == 403
    assert ask_without_source(client, str(uuid4())).status_code == 404
    session = allowed_session(client)
    assert client.post("/questions", json={"session_id": session, "question": "   "}).status_code == 422
    assert client.get(f"/sessions/{session}/questions", headers={"Authorization": ""}).status_code == 401
    with app.state.factory() as db:
        assert db.scalar(select(func.count()).select_from(Question)) == 0
