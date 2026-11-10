import pytest
from app.consent import revoke
from conftest import allowed_session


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
