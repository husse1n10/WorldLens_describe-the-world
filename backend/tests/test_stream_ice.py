import base64
import hmac
import time

from conftest import allowed_session
from pydantic import SecretStr


def test_turn_credentials_require_authentication_and_live_consent(env):
    _, client, settings = env
    session = allowed_session(client)
    url = f"/sessions/{session}/ice"
    assert client.get(url).json() == {"iceServers": []}

    secret = "a" * 64
    settings.webrtc_turn_host = "worldlens.example.com"
    settings.webrtc_turn_secret = SecretStr(secret)
    assert client.get(url, headers={"Authorization": ""}).status_code == 401
    pending = client.post("/sessions").json()["id"]
    assert client.get(f"/sessions/{pending}/ice").status_code == 403

    result = client.get(url)
    assert result.status_code == 200, result.text
    assert result.headers["Cache-Control"] == "no-store"
    assert result.json()["iceTransportPolicy"] == "relay"
    server, = result.json()["iceServers"]
    assert server["urls"] == "turn:worldlens.example.com:3478?transport=tcp"
    expiry, identity = server["username"].split(":", 1)
    assert identity == "legacy"
    assert 3500 < int(expiry) - int(time.time()) <= 3600
    expected = hmac.digest(secret.encode(), server["username"].encode(), "sha1")
    assert base64.b64decode(server["credential"]) == expected

    assert client.post(f"/sessions/{session}/stop").status_code == 200
    assert client.get(url).status_code == 409
