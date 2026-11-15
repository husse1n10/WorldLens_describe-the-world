from datetime import timedelta

from conftest import allowed_session, submit

from app import main
from app.models import Analysis, NoticeReference, utcnow


def photo(env, image, session, sequence, lines, *, score=.96, issues=None):
    app, client, _ = env
    upload = submit(client, image, session_id=session, sequence=sequence)
    assert upload.status_code == 202, upload.text
    identifier = upload.json()["id"]
    with app.state.factory.begin() as db:
        row = db.get(Analysis, identifier)
        row.status, row.active_session_id = "completed", None
        row.captured_at = utcnow() - timedelta(seconds=50 - sequence * 5)
        row.result = {
            "description": "Printed lab schedule",
            "ocr_evidence": [
                {"text": text, "score": score, "engine_version": "test", "box": [[5, y], [55, y], [55, y + 5], [5, y + 5]]}
                for y, text in zip(range(5, 41, 10), lines)
            ],
            "image_quality": {"issues": issues or []},
        }
    return identifier


def notice(client, session, action, **kwargs):
    response = client.post(f"/sessions/{session}/notices", json={"action": action, "name": "Lab schedule", **kwargs})
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def test_notice_comparison_keeps_two_sources_and_the_changed_ocr_line(env, image_bytes):
    _, client, _ = env
    session = allowed_session(client)
    before = photo(env, image_bytes, session, 1, ["LAB SESSION", "ROOM B", "10:00"])
    remembered = notice(client, session, "remember", analysis_id=before)
    assert remembered["outcome"] == "remembered" and remembered["before"]["id"] == before
    assert notice(client, session, "compare")["outcome"] == "needs_photo"
    after = photo(env, image_bytes, session, 2, ["LAB SESSION", "ROOM C", "10:00"])
    changed = notice(client, session, "compare", name="lab  schedule")
    assert changed["answer"] == "The room changed from B to C."
    assert [changed[key]["id"] for key in ("before", "after")] == [before, after]
    assert changed["before"]["captured_at"] < changed["after"]["captured_at"]
    assert [line["text"] for line in changed["after"]["highlights"]] == ["ROOM C"]
    assert changed["before"]["highlights"][0]["box"] == [[5, 15], [55, 15], [55, 20], [5, 20]]
    assert client.get(f"/sessions/{session}/notices").json()["items"] == [changed]


def test_same_text_french_and_uncertain_retake(env, image_bytes):
    _, client, _ = env
    session = allowed_session(client)
    lines = ["SÉANCE DE LABO", "SALLE B", "10:00"]
    photo(env, image_bytes, session, 1, lines)
    notice(client, session, "remember", language="fr")
    photo(env, image_bytes, session, 2, ["séance   de labo", "salle B", "10:00"])
    same = notice(client, session, "compare", language="fr")
    assert same["outcome"] == "same" and same["answer"] == "J’ai lu le même texte sur les deux photos."
    assert same["after"]["highlights"] == []
    photo(env, image_bytes, session, 3, ["SÉANCE DE LABO", "SALLE C", "10:00"], score=.7)
    unclear = notice(client, session, "compare", language="fr")
    assert unclear["outcome"] == "retake_comparison" and unclear["after"]["highlights"] == []
    assert notice(client, session, "remember")["outcome"] == "retake_reference"
    photo(env, image_bytes, session, 4, ["CAFETERIA", "OPEN", "10:00"])
    assert notice(client, session, "compare")["outcome"] == "retake_comparison"


def test_reference_scope_expiry_and_deletion(env, image_bytes):
    app, client, _ = env
    session, other = allowed_session(client), allowed_session(client)
    lines = ["LAB SESSION", "ROOM B"]
    before = photo(env, image_bytes, session, 1, lines)
    notice(client, session, "remember")
    other_photo = photo(env, image_bytes, other, 2, ["LAB SESSION", "ROOM C"])
    assert notice(client, other, "compare")["outcome"] == "missing_reference"
    assert notice(client, session, "compare", analysis_id=other_photo)["outcome"] == "needs_photo"
    assert client.get(f"/sessions/{session}/notices", headers={"Authorization": "Bearer invalid"}).status_code == 401
    with app.state.factory.begin() as db:
        db.get(Analysis, before).expires_at = utcnow() - timedelta(seconds=1)
    assert client.get(f"/sessions/{session}/notices").json()["items"] == []
    assert notice(client, session, "compare")["outcome"] == "missing_reference"
    assert client.delete(f"/sessions/{session}").status_code == 200
    assert client.get(f"/sessions/{session}/notices").status_code == 403
    with app.state.factory() as db:
        assert db.query(NoticeReference).count() == 0


def test_notice_retake_skips_server_speech(env, image_bytes, tmp_path, monkeypatch):
    _, client, cfg = env
    cfg.piper_sign_dir = tmp_path
    synthesized = []

    async def piper_audio(_, language, text):
        synthesized.append((language, text))
        return "piper-audio"

    monkeypatch.setattr(main, "piper_audio", piper_audio)
    session = allowed_session(client)
    photo(env, image_bytes, session, 1, ["LAB SESSION", "ROOM B"])
    notice(client, session, "remember")
    body = {"action": "compare", "name": "Lab schedule"}
    photo(env, image_bytes, session, 2, ["LAB SESSION", "ROOM C"], issues=["blurred"])
    retake = client.post(f"/sessions/{session}/notices?piper=true", json=body).json()
    assert retake["outcome"] == "retake_comparison" and "audio_wav" not in retake
    assert synthesized == []

    photo(env, image_bytes, session, 3, ["LAB SESSION", "ROOM C"])
    result = client.post(f"/sessions/{session}/notices?piper=true", json=body).json()
    assert result["audio_wav"] == "piper-audio"
    assert synthesized == [("en", "The room changed from B to C.")]
