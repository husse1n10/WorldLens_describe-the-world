import base64
from types import SimpleNamespace

import pytest
from conftest import allowed_session, submit

from app.chirp_voice import ChirpVoice
from app.consent import revoke
from app.models import Analysis


@pytest.mark.parametrize("outcome", ["audio", "unavailable", "revoked"])
def test_answer_speech_uses_saved_language_and_current_consent(env, tmp_path, monkeypatch, outcome):
    app, client, cfg = env
    cfg.piper_sign_dir = tmp_path
    session_id = allowed_session(client)
    asked = client.post("/questions", json={
        "session_id": session_id, "question": "Que dit le panneau ?", "language": "fr",
    })
    assert asked.status_code == 200, asked.text
    question = asked.json()
    request = {"question_id": question["id"], "language": "en"}

    async def synthesize(directory, language, text):
        assert (directory, language, text) == (tmp_path, "fr", question["answer"])
        if outcome == "revoked":
            revoke(app.state.factory, cfg, session_id)
        return None if outcome == "unavailable" else "UklGRg=="

    monkeypatch.setattr("app.main.piper_audio", synthesize)
    assert "audio_wav" not in client.post("/speech-text", json=request).json()
    result = client.post("/speech-text?piper=true", json=request)
    if outcome == "revoked":
        assert result.status_code == 404, result.text
        assert "audio_wav" not in result.json()
    else:
        assert result.status_code == 200, result.text
        assert result.headers["Cache-Control"] == "no-store"
        assert result.json()["text"] == question["answer"]
        assert result.json().get("audio_wav") == ("UklGRg==" if outcome == "audio" else None)


@pytest.mark.parametrize("source", ["answer", "observation"])
def test_chirp_requires_opt_in_and_uses_piper_after_monthly_cap(request, monkeypatch, tmp_path, image_bytes, source):
    monkeypatch.setenv("CHIRP_PROJECT_ID", "worldlens-test")
    app, client, cfg = request.getfixturevalue("env")
    cfg.piper_sign_dir = tmp_path
    session_id = allowed_session(client)
    if source == "answer":
        reply = client.post("/questions", json={
            "session_id": session_id, "question": "Que dit le panneau ?", "language": "fr",
        }).json()
        body = {"question_id": reply["id"], "language": "en"}
        locale = "fr-FR"
    else:
        capture = submit(client, image_bytes, session_id).json()
        with app.state.factory.begin() as db:
            row = db.get(Analysis, capture["id"])
            row.result = {"description": "A blue door."}
            row.status = "completed"
        body = {"analysis_id": capture["id"], "language": "en"}
        locale = "en-US"

    plain = client.post("/speech-text", json=body)
    assert plain.status_code == 200, plain.text
    expected = plain.json()
    assert "audio_wav" not in expected
    calls = []
    wav = b"RIFF\x00\x00\x00\x00WAVE" + bytes(36)

    async def synthesize(*, request, retry, timeout):
        calls.append(request)
        assert retry is None and timeout == 6
        return SimpleNamespace(audio_content=wav)

    async def close():
        pass

    async def connect(self):
        self.limit = len(expected["text"])
        self.client = SimpleNamespace(synthesize_speech=synthesize, transport=SimpleNamespace(close=close))

    async def local_voice(directory, language, text):
        assert (directory, language, text) == (tmp_path, expected["language"], expected["text"])
        return "local-audio"

    monkeypatch.setattr(ChirpVoice, "connect", connect)
    monkeypatch.setattr("app.main.piper_audio", local_voice)
    assert client.get("/status").json()["chirp_voice"] is True
    assert "audio_wav" not in client.post("/speech-text", json=body).json()
    assert not calls
    response = client.post("/speech-text?chirp=true", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["audio_wav"] == base64.b64encode(wav).decode()
    assert calls == [{
        "input": {"text": expected["text"]},
        "voice": {"language_code": locale, "name": f"{locale}-Chirp3-HD-Achernar"},
        "audio_config": {"audio_encoding": "LINEAR16"},
    }]
    assert client.post("/speech-text?chirp=true", json=body).json()["audio_wav"] == "local-audio"
    assert len(calls) == 1
