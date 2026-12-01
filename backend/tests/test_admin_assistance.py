import asyncio

from aiortc import AudioStreamTrack, RTCConfiguration, RTCPeerConnection, RTCSessionDescription, VideoStreamTrack

from app.accounts import AccountAuth
from app.schemas import ScanOptions, WebRTCOffer
from app.streaming import StreamSession
from test_accounts import env_accounts, sign_in


def create_shared_session(client, token, *, shared=True):
    identifier = client.post("/sessions", headers=token).json()["id"]
    response = client.post(f"/sessions/{identifier}/consent", headers=token, json={
        "decision": "allow", "admin_view_allowed": shared,
    })
    assert response.status_code == 200, response.text
    return identifier


def test_admin_audio_and_emergency_follow_sharing_permissions(env_accounts):
    app, client, _ = env_accounts
    alice, bob, admin = (sign_in(client, name) for name in ("alice", "bob", "monitor"))
    private = create_shared_session(client, alice, shared=False)
    shared = create_shared_session(client, alice)

    offer = {"role": "admin_audio", "sdp": "unused"}
    assert client.post(f"/sessions/{shared}/webrtc", headers=bob, json=offer).status_code == 403
    assert client.post(f"/sessions/{private}/webrtc", headers=admin, json=offer).status_code == 404
    assert client.post(f"/sessions/{shared}/webrtc", headers=admin, json=offer).status_code == 409
    assert client.post(f"/sessions/{private}/webrtc", headers=alice, json={
        "role": "publisher", "sdp": "unused", "receive_admin_audio": True,
    }).status_code == 403

    path = f"/sessions/{shared}/emergency"
    assert client.get("/admin/emergency-alerts", headers=bob).status_code == 403
    assert client.post(f"/sessions/{private}/emergency", headers=alice).status_code == 403
    assert client.post(path, headers=admin).status_code == 404
    assert client.post(path, headers=alice).status_code == 409

    async def live_session():
        app.state.hub.sessions[shared] = StreamSession(app.state.hub, shared, ScanOptions())

    client.portal.call(live_session)
    response = client.post(path, headers=alice)
    assert response.status_code == 202, response.text
    alert = response.json()
    assert client.post(path, headers=alice).json()["id"] == alert["id"]
    assert client.post(f"/sessions/{shared}/stop", headers=alice).status_code == 200
    assert client.get("/admin/emergency-alerts", headers=admin).json()["items"] == [dict(alert, owner="alice")]
    assert client.delete(f"{path}/{alert['id']}", headers=bob).status_code == 403
    assert client.delete(f"{path}/{alert['id']}", headers=admin).status_code == 204
    assert client.get("/admin/emergency-alerts", headers=admin).json() == {"items": []}


def test_admin_mic_can_turn_off_and_reconnect_to_same_phone(env_accounts):
    app, client, _ = env_accounts
    alice, admin = (sign_in(client, name) for name in ("alice", "monitor"))
    identifier = create_shared_session(client, alice)
    hub = app.state.hub
    assert isinstance(hub.accounts, AccountAuth)
    publisher = hub.accounts.authenticate(alice["Authorization"].split()[1].encode())
    monitor = hub.accounts.authenticate(admin["Authorization"].split()[1].encode())

    async def exercise():
        phone = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        phone.addTrack(VideoStreamTrack())
        phone.addTransceiver("audio", direction="recvonly")
        remote_audio = asyncio.get_running_loop().create_future()

        @phone.on("track")
        def track_received(track):
            if track.kind == "audio":
                remote_audio.set_result(track)

        async def connect(pc, actor, **options):
            await pc.setLocalDescription(await pc.createOffer())
            answer = await hub.offer(identifier, WebRTCOffer(sdp=pc.localDescription.sdp, **options), actor=actor)
            await pc.setRemoteDescription(RTCSessionDescription(sdp=answer["sdp"], type="answer"))
            return answer

        try:
            await connect(phone, publisher, receive_admin_audio=True)
            audio = await asyncio.wait_for(remote_audio, 3)
            assert hub.status(identifier)["admin_audio"]

            async def send_audio():
                microphone = RTCPeerConnection(RTCConfiguration(iceServers=[]))
                microphone.addTransceiver(AudioStreamTrack(), direction="sendonly")
                try:
                    answer = await connect(microphone, monitor, role="admin_audio")
                    frame = await asyncio.wait_for(audio.recv(), 6)
                    assert frame.sample_rate == 48000
                    await hub.close_admin_audio(identifier, answer["call_id"], publisher.login_id)
                    assert hub.sessions[identifier].admin_peer is not None
                    await hub.close_admin_audio(identifier, answer["call_id"], monitor.login_id)
                    assert hub.sessions[identifier].admin_peer is None
                    return frame.pts
                finally:
                    await microphone.close()

            first = await send_audio()
            try:
                async with asyncio.timeout(0.5):
                    while True:
                        await asyncio.wait_for(audio.recv(), 0.15)
            except TimeoutError:
                pass
            assert await send_audio() > first
            assert hub.status(identifier)["streaming"]
        finally:
            await hub.stop(identifier)
            await phone.close()

    client.portal.call(exercise)
