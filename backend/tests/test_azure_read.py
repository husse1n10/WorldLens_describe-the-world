import asyncio
import io
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from conftest import TOKEN
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.accounts import new_account
from app.azure_read import (
    AZURE_QUESTION_CONSENT_VERSION,
    AZURE_READ_CONSENT_VERSION,
    AZURE_SIGN_CONSENT_VERSION,
    RESULT_PATH,
    AzureReadError,
    read_frame,
)
from app.azure_vision import AZURE_VISION_CONSENT_VERSION, describe_frame
from app.chirp_voice import ChirpVoice
from app.config import Settings
from app.consent import revoke
from app.main import create_app
from app.models import Analysis, utcnow
from app.privacy import RedactedFrame
from app.telemetry import ModelTelemetry

ENDPOINT = "https://test-worldlens.cognitiveservices.azure.com"


@pytest.fixture
def azure_app(tmp_path, request):
    class Redactor:
        def apply(self, data):
            return RedactedFrame(b"protected image bytes", 1)

    async def render_reading(lines, language):
        return f"{language}: " + " / ".join(lines)

    async def local_answer(path, question, language):
        return "Local reading"

    async def local_photo(data):
        assert data == b"protected image bytes"
        return ["Local reading"]

    async def close():
        pass

    auth_mode = getattr(request, "param", "legacy")
    cfg = Settings(
        _env_file=None, database_url=f"sqlite:///{tmp_path / 'azure_test'}",
        auth_mode=auth_mode, app_token=TOKEN if auth_mode == "legacy" else "",
        media_dir=tmp_path / "media", audit_dir=tmp_path / "logs",
        ai_mode="local", auto_initialize=True, azure_read_endpoint=ENDPOINT, azure_read_key="test-key",
        azure_vision_endpoint=ENDPOINT, azure_vision_key="vision-key",
    )
    provider = SimpleNamespace(
        local=SimpleNamespace(
            render_reading=render_reading,
            read_photo=local_photo,
            gate=SimpleNamespace(active=False, waiters=[]),
            telemetry=ModelTelemetry(),
        ),
        answer=local_answer, close=close,
    )
    app = create_app(cfg, start_worker=False, start_cleanup=False, provider=provider, redactor=Redactor())
    headers = {"Authorization": "Bearer " + TOKEN} if auth_mode == "legacy" else {}
    with TestClient(app, base_url="https://testserver", headers=headers) as client:
        yield app, client


def session(client, version=AZURE_READ_CONSENT_VERSION, cloud=True, *, share=False):
    identifier = client.post("/sessions").json()["id"]
    granted = client.post(
        f"/sessions/{identifier}/consent",
        json={"decision": "allow", "version": version, "cloud_allowed": cloud, "admin_view_allowed": share},
    )
    assert granted.status_code == 200, granted.text
    return identifier


def capture(app, client, session_id, image_bytes, mode="read"):
    result = client.post(
        "/analyses",
        data={
            "session_id": session_id, "request_id": str(uuid4()), "sequence": 1,
            "captured_at": datetime.now(UTC).isoformat(), "scan_mode": mode,
        },
        files={"image": ("frame.jpg", image_bytes, "image/jpeg")},
    )
    assert result.status_code == 202, result.text
    identifier = result.json()["id"]
    with app.state.factory.begin() as db:
        db.get(Analysis, identifier).status = "completed"
    return identifier


def request_read(client, identifier, session_id):
    return client.post(f"/analyses/{identifier}/azure-read", json={"session_id": session_id, "language": "fr"})


def test_only_fresh_protected_read_snapshot_with_azure_consent(azure_app, image_bytes, monkeypatch):
    app, client = azure_app
    calls = []

    async def mock_read(endpoint, key, data):
        calls.append((endpoint, key, data))
        return ["مخرج"]

    monkeypatch.setattr("app.main.read_frame", mock_read)
    legacy = session(client, version="2026-10-v1")
    allowed = session(client)
    unauthorized = capture(app, client, legacy, image_bytes)
    assert request_read(client, unauthorized, legacy).status_code == 403
    assert request_read(client, unauthorized, allowed).status_code == 404
    other = session(client)
    describe = capture(app, client, other, image_bytes, mode="describe")
    assert request_read(client, describe, other).status_code == 409
    assert not calls

    identifier = capture(app, client, allowed, image_bytes)
    response = request_read(client, identifier, allowed)
    assert response.status_code == 200, response.text
    assert response.json()["answer"] == "fr: مخرج"
    assert response.json()["read_provider"] == "azure"
    assert calls == [(ENDPOINT, "test-key", b"protected image bytes")]

    with app.state.factory.begin() as db:
        db.get(Analysis, identifier).captured_at = utcnow() - timedelta(minutes=2)
    assert request_read(client, identifier, allowed).status_code == 409
    client.post(f"/sessions/{allowed}/stop")
    assert request_read(client, identifier, allowed).status_code == 409
    assert len(calls) == 1


@pytest.mark.parametrize("azure_outcome", ["unavailable", "weak"])
def test_local_fallback_when_azure_cannot_read(azure_app, image_bytes, monkeypatch, azure_outcome):
    app, client = azure_app

    async def mock_read(*_):
        if azure_outcome == "unavailable":
            raise AzureReadError("Azure unavailable")
        return []

    monkeypatch.setattr("app.main.read_frame", mock_read)
    allowed = session(client)
    identifier = capture(app, client, allowed, image_bytes)
    response = request_read(client, identifier, allowed)
    assert response.status_code == 200, response.text
    assert response.json()["answer"] == "Local reading"
    assert response.json()["read_provider"] == "local_fallback"


def test_live_read_sends_one_protected_photo_without_saving_it(azure_app, image_bytes, monkeypatch):
    app, client = azure_app
    calls = []

    async def mock_read(endpoint, key, data):
        calls.append((endpoint, key, data))
        return ["Entrance", "مخرج"]

    monkeypatch.setattr("app.main.read_frame", mock_read)
    files = {"image": ("sign.jpg", image_bytes, "image/jpeg")}
    assert client.get("/status").json()["azure_sign_consent_version"] == AZURE_SIGN_CONSENT_VERSION
    upload_session = session(client)
    assert client.post(f"/sessions/{upload_session}/read-sign", files=files).status_code == 403
    assert calls == []

    sign_session = session(client, version=AZURE_SIGN_CONSENT_VERSION)
    url = f"/sessions/{sign_session}/read-sign"
    assert client.post(url, files={"image": ("sign.jpg", b"bad pixels", "image/jpeg")}).status_code == 422
    assert calls == []
    result = client.post(url, files=files)
    assert result.status_code == 200, result.text
    assert result.headers["Cache-Control"] == "no-store"
    assert result.json()["text"] == "Entrance\nمخرج"
    assert datetime.fromisoformat(result.json()["expires_at"]) > datetime.now(UTC)
    assert calls == [(ENDPOINT, "test-key", b"protected image bytes")]
    assert client.get(f"/history?session_id={sign_session}").json()["items"] == []
    assert client.get(f"/sessions/{sign_session}/questions").json()["items"] == []
    client.post(f"/sessions/{sign_session}/stop")
    assert client.post(url, files=files).status_code == 409
    assert len(calls) == 1


@pytest.mark.parametrize("outcome", ["audio", "unavailable", "revoked"])
def test_live_read_uses_optional_sign_voice(azure_app, image_bytes, monkeypatch, tmp_path, outcome):
    app, client = azure_app
    app.state.settings.piper_sign_dir = tmp_path
    identifier = session(client, version=AZURE_SIGN_CONSENT_VERSION)

    async def mock_read(*_):
        return ["Entrée"]

    async def mock_audio(directory, language, reading):
        assert (directory, language, reading) == (tmp_path, "fr", "Entrée")
        if outcome == "revoked":
            revoke(app.state.factory, app.state.settings, identifier)
        return "UklGRg==" if outcome != "unavailable" else None

    monkeypatch.setattr("app.main.read_frame", mock_read)
    monkeypatch.setattr("app.main.piper_audio", mock_audio)
    response = client.post(
        f"/sessions/{identifier}/read-sign", data={"voice_language": "fr"},
        files={"image": ("sign.jpg", image_bytes, "image/jpeg")},
    )
    if outcome == "revoked":
        assert response.status_code == 403, response.text
    else:
        assert response.status_code == 200, response.text
        assert response.json()["text"] == "Entrée"
        assert response.json().get("audio_wav") == ("UklGRg==" if outcome == "audio" else None)


def test_sign_cloud_voice_requires_explicit_opt_in(request, image_bytes, monkeypatch):
    monkeypatch.setenv("CHIRP_PROJECT_ID", "worldlens-test")
    _, client = request.getfixturevalue("azure_app")
    identifier = session(client, version=AZURE_SIGN_CONSENT_VERSION)
    spoken = []

    async def read(*_):
        return ["Entrée principale"]

    async def voice(self, language, text):
        spoken.append((language, text))
        return "cloud-audio"

    monkeypatch.setattr("app.main.read_frame", read)
    monkeypatch.setattr(ChirpVoice, "audio", voice)
    url = f"/sessions/{identifier}/read-sign"
    photo = {"image": ("sign.jpg", image_bytes, "image/jpeg")}
    reply = client.post(url, data={"voice_language": "fr"}, files=photo)
    assert reply.status_code == 200, reply.text
    assert "audio_wav" not in reply.json() and spoken == []
    reply = client.post(url, data={"voice_language": "fr", "chirp": "true"}, files=photo)
    assert reply.status_code == 200, reply.text
    assert reply.json()["audio_wav"] == "cloud-audio"
    assert spoken == [("fr", "Entrée principale")]


@pytest.mark.parametrize("outcome", ["empty", "unavailable", "revoked"])
def test_live_read_reports_failure_or_revocation_without_guessing(azure_app, image_bytes, monkeypatch, outcome):
    app, client = azure_app
    identifier = session(client, version=AZURE_SIGN_CONSENT_VERSION)

    async def mock_read(*_):
        if outcome == "revoked":
            revoke(app.state.factory, app.state.settings, identifier)
            return ["This text should not be returned"]
        if outcome == "unavailable":
            raise AzureReadError("test provider error")
        return []

    monkeypatch.setattr("app.main.read_frame", mock_read)
    response = client.post(
        f"/sessions/{identifier}/read-sign", files={"image": ("sign.jpg", image_bytes, "image/jpeg")},
    )
    assert response.status_code == (403 if outcome == "revoked" else 200), response.text
    if outcome == "empty":
        assert response.json()["text"] == ""
    elif outcome == "unavailable":
        assert response.json()["text"] == "Local reading"
        assert response.json()["read_provider"] == "local_fallback"


def test_live_sign_read_without_cloud_consent(azure_app, image_bytes, monkeypatch):
    _, client = azure_app

    async def unexpected_azure(*_):
        pytest.fail("The sign session did not allow Azure")

    monkeypatch.setattr("app.main.read_frame", unexpected_azure)
    identifier = session(client, version=AZURE_SIGN_CONSENT_VERSION, cloud=False)
    result = client.post(
        f"/sessions/{identifier}/read-sign", files={"image": ("sign.jpg", image_bytes, "image/jpeg")},
    )
    assert result.status_code == 200, result.text
    assert result.json()["text"] == "Local reading"
    assert result.json()["read_provider"] == "local"


@pytest.mark.parametrize("outcome", ["azure", "local_fallback", "unclear", "local", "revoked"])
def test_text_question_reads_one_fresh_protected_photo(azure_app, image_bytes, monkeypatch, outcome):
    app, client = azure_app
    consent = "2026-10-v1" if outcome == "local" else AZURE_QUESTION_CONSENT_VERSION
    # Legacy cloud consent must not grant permission to call Azure Read.
    identifier = session(client, version=consent, cloud=True)
    old_photo = capture(app, client, identifier, image_bytes, mode="describe")
    photo = RedactedFrame(b"fresh protected photo", 1)
    calls = []

    async def fresh_photo(session_id):
        assert str(session_id) == identifier
        calls.append("capture")
        return photo, utcnow()

    async def azure_read(endpoint, key, data):
        assert (endpoint, key, data) == (ENDPOINT, "test-key", photo.jpeg)
        calls.append("azure")
        if outcome == "revoked":
            revoke(app.state.factory, app.state.settings, identifier)
        if outcome == "local_fallback":
            raise AzureReadError("Azure returned 429")
        return [] if outcome == "unclear" else ["CAUTION", "READING ZONE", "MAINTAIN SILENCE"]

    async def local_read(data):
        assert data == photo.jpeg
        calls.append("local")
        return ["READING ZONE"]

    monkeypatch.setattr(app.state.hub, "capture_photo", fresh_photo)
    monkeypatch.setattr(app.state.provider.local, "read_photo", local_read)
    monkeypatch.setattr("app.main.read_frame", azure_read)
    result = client.post("/questions", json={
        "session_id": identifier, "live_camera": True, "question": "What did image say?",
    })
    if outcome == "revoked":
        assert result.status_code == 403, result.text
        assert calls == ["capture", "azure"]
        assert list(app.state.settings.media_dir.iterdir()) == []
        return
    assert result.status_code == 200, result.text
    answer = result.json()
    assert answer["analysis_id"] != old_photo
    assert answer["sources"][0]["id"] == answer["analysis_id"]
    assert client.get(f'/analyses/{answer["analysis_id"]}/image').content == photo.jpeg
    assert client.get(f"/sessions/{identifier}/questions").json()["items"][0]["id"] == answer["id"]
    assert calls == ["capture", *([] if outcome == "local" else ["azure"]),
                     *(["local"] if outcome in ("local", "local_fallback") else [])]
    assert answer["read_provider"] == ("azure" if outcome == "unclear" else outcome)
    assert answer["can_retake"] == (outcome == "unclear")
    assert ("Try a clearer photo" if outcome == "unclear" else "READING ZONE") in answer["answer"]


def test_text_question_about_earlier_sign_uses_saved_photo(azure_app, image_bytes, monkeypatch):
    app, client = azure_app
    identifier = session(client, version=AZURE_QUESTION_CONSENT_VERSION)
    saved = capture(app, client, identifier, image_bytes, mode="describe")
    with app.state.factory.begin() as db:
        db.get(Analysis, saved).result = {"description": "A sign near the entrance."}

    async def unexpected_capture(*_):
        pytest.fail("An earlier-sign question should use Memory")

    async def azure_read(endpoint, key, data):
        assert (endpoint, key, data) == (ENDPOINT, "test-key", b"protected image bytes")
        return ["ENTRANCE"]

    monkeypatch.setattr(app.state.hub, "capture_photo", unexpected_capture)
    monkeypatch.setattr("app.main.read_frame", azure_read)
    client.post(f"/sessions/{identifier}/stop")
    result = client.post("/questions", json={
        "session_id": identifier, "live_camera": True, "question": "What did the last sign say?",
    })
    assert result.status_code == 200, result.text
    assert result.json()["analysis_id"] == saved
    assert result.json()["read_provider"] == "azure"
    assert "ENTRANCE" in result.json()["answer"]

    current = client.post("/questions", json={"session_id": identifier, "live_camera": True,
                                               "question": "What does this sign say?"})
    assert current.status_code == 409


@pytest.mark.parametrize(("scene", "language", "starts_with"), [
    ("dark", "en", "The photo is too dark"),
    ("flat", "fr", "Tenez le téléphone"),
    ("sharp", "en", "I couldn't read the sign"),
])
def test_empty_sign_read_returns_one_retry_hint_for_device_speech(azure_app, image_bytes, monkeypatch, tmp_path,
                                             scene, language, starts_with):
    app, client = azure_app
    app.state.settings.piper_sign_dir = tmp_path
    identifier = session(client, version=AZURE_SIGN_CONSENT_VERSION)
    photo = Image.new("RGB", (100, 80), color="black" if scene == "dark" else "white")
    if scene == "sharp":
        ImageDraw.Draw(photo).rectangle((22, 17, 79, 64), fill="black")
    encoded = io.BytesIO()
    photo.save(encoded, format="JPEG")
    monkeypatch.setattr(app.state.redactor, "apply", lambda _: RedactedFrame(encoded.getvalue(), 0))

    async def no_text(*_):
        return []

    async def voice(*_):
        pytest.fail("The device speaks retry hints without requesting server audio.")

    monkeypatch.setattr("app.main.read_frame", no_text)
    monkeypatch.setattr("app.main.piper_audio", voice)
    response = client.post(
        f"/sessions/{identifier}/read-sign", data={"voice_language": language},
        files={"image": ("sign.jpg", image_bytes, "image/jpeg")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["text"] == ""
    assert response.json()["retry_hint"].startswith(starts_with)
    assert "audio_wav" not in response.json()


@pytest.mark.parametrize("safe_location", [True, False])
def test_document_intelligence_http_contract(monkeypatch, safe_location):
    operation_path = RESULT_PATH + str(uuid4())
    requests = []

    def handler(request):
        requests.append(request.method)
        assert request.headers["Ocp-Apim-Subscription-Key"] == "test-key"
        assert request.url.params["api-version"] == "2024-11-30"
        if request.method == "POST":
            assert request.content == b"protected image"
            assert request.headers["Content-Type"] == "application/octet-stream"
            assert request.url.path.endswith("/prebuilt-read:analyze")
            origin = ENDPOINT if safe_location else "https://untrusted.example"
            return httpx.Response(202, headers={"Operation-Location": origin + operation_path})
        assert request.url.path == operation_path
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json={"status": "succeeded", "analyzeResult": {"pages": [{
            "lines": [
                {"content": "مخرج", "spans": [{"offset": 0, "length": 4}]},
                {"content": "15", "spans": [{"offset": 5, "length": 2}]},
            ],
            "words": [
                {"confidence": 0.97, "span": {"offset": 0, "length": 4}},
                {"confidence": 0.25, "span": {"offset": 5, "length": 2}},
            ],
        }]}})

    monkeypatch.setattr("app.azure_read._poll_delay", lambda _: 0)
    operation = read_frame(ENDPOINT, "test-key", b"protected image", transport=httpx.MockTransport(handler))
    if safe_location:
        assert asyncio.run(operation) == ["مخرج"]
        assert requests == ["POST", "GET", "DELETE"]
    else:
        with pytest.raises(AzureReadError):
            asyncio.run(operation)
        assert requests == ["POST"]


def test_vision_description_requires_its_own_consent_and_uses_protected_image(azure_app, image_bytes, monkeypatch):
    app, client = azure_app
    sent = []

    async def describe(endpoint, key, image):
        sent.append((endpoint, key, image))
        return "A cup on a desk.", ["cup"]

    monkeypatch.setattr("app.main.describe_frame", describe)
    read_session = session(client)
    read_image = capture(app, client, read_session, image_bytes, mode="describe")
    vision_session = session(client, version=AZURE_VISION_CONSENT_VERSION)
    vision_image = capture(app, client, vision_session, image_bytes, mode="describe")

    def call(identifier, session_id):
        return client.post(
            f"/analyses/{identifier}/azure-describe",
            json={"session_id": session_id, "language": "en"},
        )

    assert call(read_image, read_session).status_code == 403
    assert call(vision_image, read_session).status_code == 404
    assert request_read(client, vision_image, vision_session).status_code == 403
    assert sent == []
    result = call(vision_image, vision_session)
    assert result.status_code == 200, result.text
    assert result.json()["answer"] == "A cup on a desk. Possible objects: cup."
    assert result.json()["description_provider"] == "azure"
    assert sent == [(ENDPOINT, "vision-key", b"protected image bytes")]


@pytest.mark.parametrize("azure_app", ["accounts"], indirect=True)
def test_only_the_owner_can_send_a_shared_photo_to_azure(azure_app, image_bytes, monkeypatch):
    app, client = azure_app
    password = "test-account-password"
    users = {"owner": "user", "other": "user", "monitor": "admin"}
    with app.state.factory.begin() as db:
        db.add_all(new_account(name, password, role) for name, role in users.items())
    assert client.get("/sessions", headers={"Authorization": "Bearer " + TOKEN}).status_code == 401
    headers = {}
    for name in users:
        response = client.post("/auth/login", json={"username": name, "password": password})
        assert response.status_code == 200, response.text
        headers[name] = {"Authorization": "Bearer " + response.json()["access_token"]}
    client.headers.update(headers["owner"])
    calls = []

    async def read(*args):
        calls.append("read")
        return ["Entrance"]

    async def describe(*args):
        calls.append("describe")
        return "A cup on a desk.", ["cup"]

    monkeypatch.setattr("app.main.read_frame", read)
    monkeypatch.setattr("app.main.describe_frame", describe)
    for mode, version in (("read", AZURE_READ_CONSENT_VERSION), ("describe", AZURE_VISION_CONSENT_VERSION)):
        session_id = session(client, version=version, share=True)
        photo = capture(app, client, session_id, image_bytes, mode=mode)
        url = f"/analyses/{photo}/azure-{mode}"
        assert client.get(f"/analyses/{photo}", headers=headers["monitor"]).status_code == 200
        for name in ("other", "monitor"):
            response = client.post(url, json={"session_id": session_id}, headers=headers[name])
            assert response.status_code == 404
        response = client.post(url, json={"session_id": session_id})
        assert response.status_code == 200, response.text
    assert calls == ["read", "describe"]


def test_vision_image_analysis_request_and_result():
    def handler(request):
        assert request.method == "POST"
        assert request.url.path == "/computervision/imageanalysis:analyze"
        assert request.url.params["api-version"] == "2024-02-01"
        assert request.url.params["features"] == "caption,objects"
        assert request.headers["Ocp-Apim-Subscription-Key"] == "vision-key"
        assert request.content == b"protected image bytes"
        return httpx.Response(200, json={
            "captionResult": {"text": "A cup on a desk.", "confidence": .85},
            "objectsResult": {"values": [{"tags": [
                {"name": "cup", "confidence": .94},
                {"name": "unknown", "confidence": .15},
            ]}]},
        })

    result = asyncio.run(describe_frame(
        ENDPOINT, "vision-key", b"protected image bytes", transport=httpx.MockTransport(handler),
    ))
    assert result == ("A cup on a desk.", ["cup"])


def test_depth_matches_only_protected_frames_inside_active_local_consent(azure_app, image_bytes, monkeypatch):
    from app.consent import CONSENT_VERSION

    app, client = azure_app
    local = app.state.provider.local
    expected = [0.2, 0.1, 0.6, 0.85]
    seen = []

    async def run(fn, frame, label, *, priority):
        assert priority == 0
        return fn(frame, label)

    def match(frame, label):
        assert frame == b"protected image bytes"
        assert label == "chair"
        seen.append(label)
        return expected

    monkeypatch.setattr(local, "run", run, raising=False)
    monkeypatch.setattr(local, "unique_target_box", match, raising=False)

    def measure(owner, count=3):
        return client.post(
            f"/sessions/{owner}/depth-target",
            data={"target": "chair", "rotation": "90"},
            files=[("images", ("image.jpg", image_bytes, "image/jpeg")) for _ in range(count)],
        )

    assert measure(session(client)).status_code == 403
    owner = session(client, version=CONSENT_VERSION, cloud=False)
    assert measure(owner, count=2).status_code == 422
    assert seen == []
    result = measure(owner)
    assert result.status_code == 200, result.text
    assert result.json() == {"boxes": [expected, expected, expected]}
    assert seen == ["chair"] * 3
    assert client.get(f"/history?session_id={owner}").json()["items"] == []
    monkeypatch.setattr(local, "unique_target_box", lambda *_: None)
    assert measure(owner).json() == {"boxes": []}
    client.post(f"/sessions/{owner}/stop")
    assert measure(owner).status_code == 409
