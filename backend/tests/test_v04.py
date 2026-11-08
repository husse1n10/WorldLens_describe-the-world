import asyncio
import io
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import numpy as np
import pytest
from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
from av import VideoFrame
from conftest import TOKEN, allowed_session, submit
from PIL import Image, ImageDraw
from sqlalchemy import func, select
from test_api import complete

from app.memory import retrieve
from app.models import Analysis, PendingDeletion, Question, utcnow
from app.privacy import FaceRedactor, FrameSelector, PrivacyError, RedactedFrame
from app.repository import enqueue
from app.schemas import ScanOptions, WebRTCOffer
from app.streaming import StreamHub
from app.worker import cleanup


def raw_submit(client, image, session):
    return client.post(
        "/analyses",
        data={
            "session_id": session,
            "request_id": str(uuid4()),
            "sequence": 1,
            "captured_at": datetime.now(timezone.utc).isoformat(),
        },
        files={"image": ("frame.jpg", image, "image/jpeg")},
    )


def test_pending_denied_and_stopped_never_capture(env, image_bytes):
    _, client, cfg = env
    session = client.post("/sessions").json()["id"]
    assert raw_submit(client, image_bytes, session).status_code == 403
    assert client.post(f"/sessions/{session}/consent", json={"decision": "deny"}).status_code == 200
    assert raw_submit(client, image_bytes, session).status_code == 403
    assert client.post(f"/sessions/{session}/consent", json={"decision": "allow"}).status_code == 409
    session = allowed_session(client)
    assert client.post(f"/sessions/{session}/stop").status_code == 200
    assert raw_submit(client, image_bytes, session).status_code == 409
    assert not list(cfg.media_dir.iterdir())


def test_privacy_failure_and_raw_admission_fail_closed(env, image_bytes, monkeypatch):
    app, client, cfg = env
    session = allowed_session(client)

    def fail(_):
        raise PrivacyError("Detector unavailable")

    monkeypatch.setattr(app.state.redactor, "apply", fail)
    assert raw_submit(client, image_bytes, session).status_code == 503
    with pytest.raises(ValueError):
        enqueue(app.state.factory, cfg, session, uuid4(), 1, utcnow(), image_bytes)
    assert not list(cfg.media_dir.iterdir())


def test_cloud_requires_separate_permission(env, image_bytes):
    _, client, cfg = env
    cfg.ai_mode = "hf_space"
    session = client.post("/sessions").json()["id"]
    assert client.post(f"/sessions/{session}/consent", json={"decision": "allow"}).status_code == 200
    assert raw_submit(client, image_bytes, session).status_code == 403
    assert not list(cfg.media_dir.iterdir())


def test_revoke_purges_every_derived_record_and_retries_locked_files(env, image_bytes, monkeypatch):
    app, client, cfg = env
    result = submit(client, image_bytes).json()
    complete(app)
    identifier, session = result["id"], result["session_id"]
    client.post("/questions", json={"analysis_id": identifier, "question": "What is here?"})
    client.patch(f"/analyses/{identifier}", json={"saved": True})
    original = Path.unlink

    def locked(path, *args, **kwargs):
        if path.name == identifier + ".jpg":
            raise PermissionError("Test file lock")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as context:
        context.setattr(Path, "unlink", locked)
        response = client.delete(f"/sessions/{session}")
        assert response.json()["files_pending_cleanup"] == 1
        assert client.get(f"/analyses/{identifier}/image").status_code == 404
        with app.state.factory() as db:
            assert db.scalar(select(func.count()).select_from(Analysis)) == 0
            assert db.scalar(select(func.count()).select_from(Question)) == 0
            assert db.scalar(select(func.count()).select_from(PendingDeletion)) == 1
    assert client.delete(f"/sessions/{session}").json()["files_pending_cleanup"] == 0
    assert not list(cfg.media_dir.iterdir())


@pytest.mark.asyncio
async def test_revocation_while_ai_answers_discards_result(env, image_bytes, monkeypatch):
    app, client, _ = env
    result = submit(client, image_bytes).json()
    await asyncio.to_thread(complete, app)
    entered, release = asyncio.Event(), asyncio.Event()

    async def slow(*args):
        entered.set()
        await release.wait()
        return "This answer must not be retained."

    monkeypatch.setattr(app.state.provider, "answer", slow)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app),
        base_url="http://test",
        headers={"Authorization": "Bearer " + TOKEN},
    ) as ac:
        task = asyncio.create_task(
            ac.post("/questions", json={"analysis_id": result["id"], "question": "What?"})
        )
        await asyncio.wait_for(entered.wait(), 3)
        assert (await ac.delete("/sessions/" + result["session_id"])).status_code == 200
        release.set()
        assert (await task).status_code == 404
    with app.state.factory() as db:
        assert db.scalar(select(func.count()).select_from(Question)) == 0


def test_memory_is_scoped_to_session_time_and_privacy(env, image_bytes):
    app, client, cfg = env
    first = submit(client, image_bytes).json()
    complete(app)
    other = submit(client, image_bytes).json()
    complete(app)
    with app.state.factory.begin() as db:
        for identifier in (first["id"], other["id"]):
            row = db.get(Analysis, identifier)
            row.embedding = [1.0, 0.0]
            row.embedding_model = cfg.clip_model
            row.search_text = "EXIT door sign"
            row.result = {"description": "A door with an EXIT sign", "readable_text": ["EXIT"]}
    results = retrieve(app.state.factory, first["session_id"], "door", [1.0, 0.0], cfg.clip_model, 300)
    assert [r["id"] for r in results] == [first["id"]]
    response = client.post("/questions", json={"session_id": first["session_id"], "question": "door"})
    assert response.status_code == 200 and response.json()["sources"][0]["id"] == first["id"]
    with app.state.factory.begin() as db:
        db.get(Analysis, first["id"]).captured_at = utcnow() - timedelta(minutes=10)
    assert retrieve(app.state.factory, first["session_id"], "door", [1.0, 0.0], cfg.clip_model, 300) == []
    assert (
        client.post("/questions", json={"session_id": first["session_id"], "question": "door"}).json()[
            "sources"
        ]
        == []
    )


def test_expired_saved_answers_inaccessible_before_cleanup(env, image_bytes):
    app, client, cfg = env
    frame = submit(client, image_bytes).json()
    complete(app)
    answer = client.post("/questions", json={"analysis_id": frame["id"], "question": "What?"}).json()
    with app.state.factory.begin() as db:
        row = db.get(Analysis, frame["id"])
        row.saved = True
        row.expires_at = utcnow() - timedelta(seconds=1)
    assert client.get(f"/analyses/{frame['id']}/image").status_code == 404
    assert client.post("/speech-text", json={"question_id": answer["id"]}).status_code == 404
    assert client.get("/history").json()["items"] == []
    cleanup(app.state.factory, cfg)
    with app.state.factory() as db:
        assert db.get(Analysis, frame["id"]) is None
        assert db.get(Question, answer["id"]) is None


def test_actual_masking_and_quality_selection(tmp_path):
    model = tmp_path / "face_detection_yunet.onnx"
    model.touch()
    redactor = FaceRedactor(tmp_path)

    class Detector:
        def setInputSize(self, size):
            pass

        def detect(self, image):
            return None, np.array([[30, 20, 20, 20]])

    redactor._detector = Detector()
    image = Image.new("RGB", (100, 80), "white")
    out = io.BytesIO()
    image.save(out, "JPEG")
    result = redactor.apply(out.getvalue())
    pixels = np.asarray(Image.open(io.BytesIO(result.jpeg)))
    assert result.faces == 1 and pixels[25:35, 35:45].mean() < 40
    assert pixels[:5, :5].mean() > 245
    selector = FrameSelector()
    assert not selector.accept(out.getvalue())[0]  # featureless image
    draw = ImageDraw.Draw(image)
    for x in range(0, 100, 10):
        draw.rectangle((x, 0, x + 4, 80), fill="black")
    out = io.BytesIO()
    image.save(out, "JPEG")
    assert selector.accept(out.getvalue())[0]
    assert not selector.accept(out.getvalue())[0]  # duplicate


@pytest.mark.asyncio
async def test_real_webrtc_sends_only_processed_video_and_stops_on_revoke(env):
    app, client, cfg = env
    identifier = allowed_session(client)

    class SolidRedactor:
        calls = 0

        def apply(self, data):
            self.calls += 1
            out = io.BytesIO()
            Image.new("RGB", (160, 120), (32, 32, 32)).save(out, "JPEG")
            return RedactedFrame(out.getvalue(), 1)

    class Camera(VideoStreamTrack):
        async def recv(self):
            pts, base = await self.next_timestamp()
            frame = VideoFrame.from_image(Image.new("RGB", (160, 120), "white"))
            frame.pts, frame.time_base = pts, base
            return frame

    protector = SolidRedactor()
    hub = StreamHub(app.state.factory, cfg, protector)
    publisher = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    viewer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    received = asyncio.Future()

    @viewer.on("track")
    def on_track(track):
        if not received.done():
            received.set_result(track)

    try:
        publisher.addTrack(Camera())
        await publisher.setLocalDescription(await publisher.createOffer())
        answer = await hub.offer(
            identifier,
            WebRTCOffer(
                sdp=publisher.localDescription.sdp, type="offer", role="publisher", options=ScanOptions()
            ),
        )
        await publisher.setRemoteDescription(RTCSessionDescription(**answer))
        viewer.addTransceiver("video", direction="recvonly")
        await viewer.setLocalDescription(await viewer.createOffer())
        answer = await hub.offer(
            identifier, WebRTCOffer(sdp=viewer.localDescription.sdp, type="offer", role="viewer")
        )
        await viewer.setRemoteDescription(RTCSessionDescription(**answer))
        track = await asyncio.wait_for(received, 10)
        frame = await asyncio.wait_for(track.recv(), 15)
        assert 20 < np.asarray(frame.to_image()).mean() < 50  # never the raw white camera frame
        assert protector.calls > 0
        bus = hub.sessions[identifier]
        assert all(t.frames.maxsize == 1 for t in bus.viewers)
        await asyncio.to_thread(client.delete, "/sessions/" + identifier)
        for _ in range(40):
            if not hub.status(identifier)["streaming"]:
                break
            await asyncio.sleep(0.1)
        assert not hub.status(identifier)["streaming"]
    finally:
        await hub.close()
        await publisher.close()
        await viewer.close()


def test_unchanged_scene_refreshes_without_storing_every_frame(monkeypatch):
    import app.privacy as privacy

    image = Image.new("RGB", (160, 160), "white")
    draw = ImageDraw.Draw(image)
    for x in range(0, 160, 10):
        draw.line((x, 0, x, 160), fill="black", width=3)
    output = io.BytesIO()
    image.save(output, format="JPEG")
    now = [100.0]
    monkeypatch.setattr(privacy.time, "monotonic", lambda: now[0])
    selector = FrameSelector()
    assert selector.accept(output.getvalue())[0]
    now[0] += 4
    assert not selector.accept(output.getvalue())[0]
    now[0] += 57
    assert selector.accept(output.getvalue())[0]


def test_local_safety_and_identity_questions_do_not_reach_vision(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from app.local_models import LocalModels

    models = LocalModels(SimpleNamespace())
    monkeypatch.setattr(models, "translate", lambda text, source, target: text)

    def should_not_run(*args):
        raise AssertionError("This question must not invoke image inference")

    monkeypatch.setattr(models, "_vision", should_not_run)
    missing_image = tmp_path / "never-open.jpg"
    for question in ("Is this route safe?", "Can I walk forward?", "Can I cross?"):
        assert "cannot" in models._answer(missing_image, question, "en").lower()
    assert "do not identify" in models._answer(missing_image, "Who is that person?", "en")
    assert "cannot" in models._guard("The road is safe.").lower()
    assert models._guard("There is a chair.") == "There is a chair."
    models.pool.shutdown(wait=True)
