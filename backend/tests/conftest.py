import io
import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from app.config import Settings
from app.main import create_app
from app.models import Base, QueueControl
from app.privacy import RedactedFrame

TOKEN = "test-only-" + "a" * 40


def pytest_addoption(parser):
    parser.addoption('--webrtc-loopback', action='store_true', default=False,
                     help='Use 127.0.0.1 for the synthetic WebRTC integration test only; does not verify phone/LAN.')


@pytest.fixture(autouse=True)
def synthetic_loopback_transport(request, monkeypatch, record_testsuite_property):
    if (request.config.getoption('--webrtc-loopback')
            and request.node.name == 'test_real_webrtc_sends_only_processed_video_and_stops_on_revoke'):
        import aioice.ice

        # Only interface discovery is substituted. Real peer negotiation,
        # sockets, encoded video, protected output and revocation still run.
        monkeypatch.setattr(aioice.ice, 'get_host_addresses', lambda use_ipv4, use_ipv6: ['127.0.0.1'] if use_ipv4 else [])
        record_testsuite_property('webrtc_transport_scope', 'synthetic IPv4 loopback; phone/LAN not tested')


@pytest.fixture
def image_bytes():
    output = io.BytesIO()
    Image.new("RGB", (64, 48), "teal").save(output, "JPEG")
    return output.getvalue()


@pytest.fixture(scope="session")
def test_database(tmp_path_factory):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        url = "sqlite:///" + (tmp_path_factory.mktemp("database") / "world_test").as_posix()
    if not (make_url(url).database or "").endswith("_test"):
        raise RuntimeError("Refusing to reset a database whose name does not end in _test")
    engine = create_engine(url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    try:
        yield url
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def env(tmp_path, test_database):
    cfg = Settings(
        _env_file=None,
        database_url=test_database,
        app_token=TOKEN,
        media_dir=tmp_path / "media",
        audit_dir=tmp_path / "logs",
        ai_mode="demo",
    )
    app = create_app(cfg, start_worker=False, start_cleanup=False, redactor=TestRedactor())
    # Isolate rows without repeatedly rebuilding InnoDB tablespaces.
    with app.state.factory.begin() as db:
        for table in reversed(Base.metadata.sorted_tables):
            db.execute(table.delete())
        db.add(QueueControl(id=1))
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + TOKEN
        yield app, client, cfg


class TestRedactor:
    """Explicit stub for API contract tests. Real redaction is tested separately."""

    def apply(self, data):
        return RedactedFrame(data, 0)


def allowed_session(client):
    identifier = client.post("/sessions").json()["id"]
    assert (
        client.post(
            f"/sessions/{identifier}/consent",
            json={"decision": "allow", "cloud_allowed": True, "version": "2026-10-v1"},
        ).status_code
        == 200
    )
    return identifier


def submit(client, image, session_id=None, request_id=None, sequence=1):
    session_id = session_id or allowed_session(client)
    # Legacy contract tests construct sessions explicitly; opt them into the new protocol.
    status = client.get(f"/sessions/{session_id}")
    if status.status_code == 200 and status.json()["consent"] == "pending":
        client.post(
            f"/sessions/{session_id}/consent",
            json={"decision": "allow", "cloud_allowed": True, "version": "2026-10-v1"},
        )
    return client.post(
        "/analyses",
        data={
            "session_id": session_id,
            "request_id": request_id or str(uuid4()),
            "sequence": sequence,
            "captured_at": datetime.now(timezone.utc).isoformat(),
        },
        files={"image": ("../../unsafe.jpg", image, "image/jpeg")},
    )
