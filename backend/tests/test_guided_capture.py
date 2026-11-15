from types import SimpleNamespace

from conftest import TOKEN, TestRedactor
from fastapi.testclient import TestClient

from app import main
from app.azure_read import AZURE_SIGN_CONSENT_VERSION
from app.config import Settings


def test_sign_voice_synthesizes_text_only_and_falls_back_to_piper(test_database, tmp_path, monkeypatch, image_bytes):
    cfg = Settings(
        _env_file=None, database_url=test_database, app_token=TOKEN, ai_mode="local",
        media_dir=tmp_path / "media", audit_dir=tmp_path / "logs",
        chirp_project_id="worldlens-test", piper_sign_dir=tmp_path,
    )
    lines = []
    voice_calls = []
    achernar_ready = True

    async def read_photo(_):
        return lines

    async def close():
        pass

    async def chirp_audio(language, text):
        voice_calls.append(("Achernar", language, text))
        return "achernar-audio" if achernar_ready else None

    async def piper_audio(_, language, text):
        voice_calls.append(("Piper", language, text))
        return "piper-audio"

    def chirp_voice(project, credentials, speaker, ledger, limit):
        assert speaker == "Achernar"
        return SimpleNamespace(audio=chirp_audio, close=close)

    monkeypatch.setattr(main, "ChirpVoice", chirp_voice)
    monkeypatch.setattr(main, "piper_audio", piper_audio)
    provider = SimpleNamespace(close=close, local=SimpleNamespace(read_photo=read_photo, telemetry=SimpleNamespace()))
    app = main.create_app(cfg, start_worker=False, start_cleanup=False, provider=provider, redactor=TestRedactor())
    with TestClient(app, headers={"Authorization": "Bearer " + TOKEN}) as client:
        session = client.post("/sessions").json()["id"]
        consent = client.post(f"/sessions/{session}/consent", json={
            "decision": "allow", "cloud_allowed": False, "version": AZURE_SIGN_CONSENT_VERSION,
        })
        assert consent.status_code == 200, consent.text

        def read(language):
            response = client.post(
                f"/sessions/{session}/read-sign", data={"voice_language": language, "chirp": "true"},
                files={"image": ("sign.jpg", image_bytes, "image/jpeg")},
            )
            assert response.status_code == 200, response.text
            return response.json()

        retry = read("en")
        assert retry["text"] == "" and retry["retry_hint"] and "audio_wav" not in retry
        assert voice_calls == []

        lines[:] = ["ROOM C"]
        assert read("en")["audio_wav"] == "achernar-audio"
        assert voice_calls == [("Achernar", "en", "ROOM C")]

        achernar_ready = False
        lines[:] = ["SALLE C"]
        assert read("fr")["audio_wav"] == "piper-audio"
        assert voice_calls[-2:] == [("Achernar", "fr", "SALLE C"), ("Piper", "fr", "SALLE C")]
