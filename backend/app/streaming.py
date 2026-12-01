"""LAN WebRTC media, with bounded raw/processed buffers and privacy-first fan-out."""

import asyncio
import contextlib
import io
import time
from dataclasses import dataclass
from fractions import Fraction
from uuid import uuid4

from aiortc import (
    RTCConfiguration,
    RTCPeerConnection,
    RTCSessionDescription,
    VideoStreamTrack,
)
from aiortc.mediastreams import MediaStreamError
from av import VideoFrame
from fastapi import HTTPException
from PIL import Image

from .accounts import LEGACY_ACTOR
from .admin_audio import AdminAudioTrack
from .consent import check_allowed
from .live_audio import QuestionAudio
from .models import utcnow
from .privacy import FrameSelector
from .repository import enqueue


VIEWER_CONNECT_TIMEOUT_SECONDS = 15


class ProcessedTrack(VideoStreamTrack):
    def __init__(self):
        super().__init__()
        self.frames = asyncio.Queue(maxsize=1)

    def publish(self, image, pts):
        if self.readyState != "live":
            return
        if self.frames.full():
            self.frames.get_nowait()
        self.frames.put_nowait((image, pts))

    async def recv(self):
        sample = await self.frames.get()
        if sample is None:
            raise MediaStreamError
        image, pts = sample
        # WebRTC encoders run in separate threads and can modify their input
        # frame. Each viewer must own its VideoFrame and pixel buffer.
        frame = VideoFrame.from_image(image)
        frame.pts = pts
        frame.time_base = Fraction(1, 90000)
        return frame

    def stop(self):
        super().stop()
        if self.frames.full():
            self.frames.get_nowait()
        self.frames.put_nowait(None)


class StreamSession:
    def __init__(self, hub, session_id, options, *, share_question_audio=False, receive_admin_audio=False):
        self.hub, self.id, self.options = hub, session_id, options
        self.raw = None
        self.preview_frame = None
        self.changed = asyncio.Event()
        self.photo_request = None
        self.closed = False
        self.tasks = set()
        self.viewers = set()
        self.question_audio = QuestionAudio() if share_question_audio else None
        self.admin_audio = AdminAudioTrack() if receive_admin_audio else None
        self.admin_peer = None
        self.selector = FrameSelector()
        self.last_sample = 0.0
        self.frames = self.selected = self.sequence = 0
        self.message = "Waiting for camera video."

    def attach(self, track):
        for coro in (self.receive(track), self.process()):
            task = asyncio.create_task(coro)
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def receive(self, track):
        try:
            while not self.closed:
                # Continuously drain the decoder: one replaceable raw frame, not an AI backlog.
                self.raw = await asyncio.wait_for(track.recv(), timeout=20)
                self.changed.set()
        except (MediaStreamError, TimeoutError):
            self.message = "Camera disconnected."
            asyncio.create_task(self.hub.stop(self.id))
        except asyncio.CancelledError:
            raise
        except Exception:
            self.message = "Video reception failed."
            asyncio.create_task(self.hub.stop(self.id))

    def protect(self, frame):
        image = frame.to_image()
        image.thumbnail((960, 720))
        output = io.BytesIO()
        image.save(output, "JPEG", quality=85)
        return self.hub.redactor.apply(output.getvalue())

    async def next_photo(self):
        if self.closed:
            return None
        if self.photo_request is not None:
            raise HTTPException(429, "Another photo is being taken.")
        request = self.photo_request = asyncio.get_running_loop().create_future()
        try:
            return await asyncio.wait_for(request, timeout=3)
        except TimeoutError:
            return None
        finally:
            self.photo_request = None

    async def process(self):
        while not self.closed:
            await self.changed.wait()
            self.changed.clear()
            source, self.raw = self.raw, None
            if source is None:
                continue
            photo_request = self.photo_request
            try:
                await asyncio.to_thread(
                    check_allowed,
                    self.hub.factory,
                    self.id,
                    capture=True,
                    cloud=self.hub.settings.ai_mode in ("hf_space", "remote"),
                )
                captured = utcnow()
                protected = await asyncio.to_thread(self.protect, source)
                if self.closed:
                    return
                if photo_request is not None and not photo_request.done():
                    photo_request.set_result((protected, captured))
                self.frames += 1
                self.preview_frame = (time.monotonic(), protected.jpeg)
                if self.viewers:
                    with Image.open(io.BytesIO(protected.jpeg)) as image:
                        protected_image = image.convert("RGB")
                    pts = int(time.monotonic() * 90000)
                    for viewer in self.viewers:
                        viewer.publish(protected_image, pts)
                if time.monotonic() - self.last_sample < self.hub.settings.sample_interval_seconds:
                    continue
                self.last_sample = time.monotonic()
                previous = self.selector.previous
                previous_time = self.selector.last_accepted
                accepted, self.message = await asyncio.to_thread(self.selector.accept, protected.jpeg)
                if not accepted:
                    continue
                try:
                    self.sequence += 1
                    await asyncio.to_thread(
                        enqueue,
                        self.hub.factory,
                        self.hub.settings,
                        self.id,
                        uuid4(),
                        self.sequence,
                        captured,
                        protected,
                        self.options,
                    )
                    self.selected += 1
                except HTTPException as exc:
                    self.selector.previous = previous
                    self.selector.last_accepted = previous_time
                    if exc.status_code not in (409, 429):
                        raise
                    self.message = "AI is busy; keeping the live stream current."
            except asyncio.CancelledError:
                raise
            except Exception:
                self.message = "Capture stopped: privacy, permission or video processing failed."
                asyncio.create_task(self.hub.stop(self.id))
                return

    async def close(self):
        self.closed = True
        self.raw = None
        self.preview_frame = None
        if self.photo_request is not None and not self.photo_request.done():
            self.photo_request.set_result(None)
        self.selector.previous = None
        for viewer in self.viewers:
            viewer.stop()
        self.viewers.clear()
        if self.question_audio is not None:
            self.question_audio.close()
        if self.admin_audio is not None:
            self.admin_audio.stop()
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task


@dataclass
class Peer:
    session_id: str
    role: str
    output: ProcessedTrack | None
    login_id: str | None
    timer: asyncio.TimerHandle | None = None
    connect_timer: asyncio.TimerHandle | None = None
    call_id: str | None = None


class StreamHub:
    def __init__(self, factory, settings, redactor, *, accounts=None):
        self.factory, self.settings, self.redactor = factory, settings, redactor
        self.sessions = {}
        self.peers = {}
        self.last_status = {}
        self.accounts = accounts

    async def offer(self, identifier, body, *, actor=LEGACY_ACTOR):
        identifier = str(identifier)
        await asyncio.to_thread(
            check_allowed,
            self.factory,
            identifier,
            capture=True,
            cloud=self.settings.ai_mode in ("hf_space", "remote"),
        )
        if body.role == "publisher":
            if identifier in self.sessions:
                raise HTTPException(409, "This session already has a camera stream.")
            if len(self.sessions) >= 2:
                raise HTTPException(429, "At most two camera sessions are supported on this laptop.")
            bus = StreamSession(
                self, identifier, body.options,
                share_question_audio=actor.user_id is not None and body.share_question_audio,
                receive_admin_audio=body.receive_admin_audio,
            )
            self.sessions[identifier] = bus
        else:
            bus = self.sessions.get(identifier)
            if not bus or bus.closed:
                raise HTTPException(409, "Start the phone camera stream first.")
            if body.role == "viewer" and len(bus.viewers) >= 3:
                raise HTTPException(429, "The viewer limit is reached.")
            if body.role == "admin_audio":
                if bus.admin_audio is None:
                    raise HTTPException(409, "This phone has not enabled administrator audio.")
                if bus.admin_peer is not None:
                    raise HTTPException(409, "An administrator microphone is already connected.")
        pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        output = ProcessedTrack() if body.role == "viewer" else None
        peer = Peer(identifier, body.role, output, actor.login_id)
        self.peers[pc] = peer
        if body.role == "admin_audio":
            bus.admin_peer = pc
            peer.call_id = str(uuid4())
        if actor.expires_at:
            delay = max(0, (actor.expires_at - utcnow()).total_seconds())
            peer.timer = asyncio.get_running_loop().call_later(
                delay, lambda: asyncio.create_task(self._disconnect(pc))
            )
        if output:
            bus.viewers.add(output)
            pc.addTrack(output)
        if body.role != "publisher":
            peer.connect_timer = asyncio.get_running_loop().call_later(
                VIEWER_CONNECT_TIMEOUT_SECONDS,
                lambda: asyncio.create_task(self._expire_unconnected_peer(pc)),
            )

        admin_track = None

        @pc.on("track")
        def on_track(track):
            nonlocal admin_track
            if body.role == "publisher" and track.kind == "video":
                bus.attach(track)
            elif body.role == "admin_audio" and track.kind == "audio":
                admin_track = track

                @track.on("ended")
                async def microphone_ended():
                    await self._disconnect(pc)
            else:
                track.stop()

        @pc.on("connectionstatechange")
        async def state_changed():
            if pc.connectionState == "connected" and peer.connect_timer:
                peer.connect_timer.cancel()
                peer.connect_timer = None
            if pc.connectionState in ("failed", "closed", "disconnected"):
                await self._disconnect(pc)

        try:
            await pc.setRemoteDescription(RTCSessionDescription(sdp=body.sdp, type=body.type))
            if body.role == "publisher":
                videos = [t for t in pc.getTransceivers() if t.kind == "video"]
                if len(videos) != 1:
                    raise ValueError("Offer exactly one video track")
                if bus.admin_audio is not None:
                    audio = [t for t in pc.getTransceivers() if t.kind == "audio"]
                    if len(audio) != 1:
                        raise ValueError("Offer one receive-only audio track")
                    audio[0].sender.replaceTrack(bus.admin_audio)
                    audio[0].direction = "sendonly"
            if body.role == "admin_audio":
                if admin_track is None or len(pc.getTransceivers()) != 1:
                    raise ValueError("Offer exactly one microphone track")
            await pc.setLocalDescription(await pc.createAnswer())
            await asyncio.to_thread(check_allowed, self.factory, identifier, capture=True)
            if actor.login_id and not await asyncio.to_thread(self.accounts.active, actor):
                raise HTTPException(401, "Sign in again before connecting video.")
            if pc not in self.peers:
                raise HTTPException(409, "The video connection closed before it was ready.")
            answer = {"sdp": pc.localDescription.sdp, "type": pc.localDescription.type}
            if peer.call_id:
                bus.admin_audio.listen(admin_track)
                answer["call_id"] = peer.call_id
            return answer
        except (Exception, asyncio.CancelledError) as exc:
            await self._disconnect(pc)
            if isinstance(exc, asyncio.CancelledError):
                raise
            if isinstance(exc, HTTPException):
                raise
            raise HTTPException(
                422, "WebRTC negotiation failed. Check the browser, network and offer."
            ) from exc

    async def _expire_unconnected_peer(self, pc):
        if pc.connectionState != "connected":
            await self._disconnect(pc)

    def _forget(self, pc):
        peer = self.peers.pop(pc, None)
        if peer:
            if peer.timer:
                peer.timer.cancel()
            if peer.connect_timer:
                peer.connect_timer.cancel()
            bus = self.sessions.get(peer.session_id)
            if bus and bus.admin_peer is pc:
                bus.admin_audio.mute()
                bus.admin_peer = None
            if peer.output:
                if bus:
                    bus.viewers.discard(peer.output)
                peer.output.stop()
        return peer

    async def _disconnect(self, pc):
        peer = self._forget(pc)
        if peer:
            if peer.role == "publisher":
                await self.stop(peer.session_id)
            await pc.close()

    async def close_login(self, login_id):
        for pc, peer in list(self.peers.items()):
            if peer.login_id == login_id:
                await self._disconnect(pc)

    async def close_admin_audio(self, identifier, call_id, login_id):
        bus = self.sessions.get(str(identifier))
        pc = bus.admin_peer if bus else None
        peer = self.peers.get(pc)
        if peer and peer.call_id == str(call_id) and peer.login_id == login_id:
            await self._disconnect(pc)

    async def stop(self, identifier):
        identifier = str(identifier)
        bus = self.sessions.pop(identifier, None)
        if bus:
            self.last_status[identifier] = {
                "streaming": False,
                "processed_frames": bus.frames,
                "selected_frames": bus.selected,
                "message": bus.message,
            }
            if len(self.last_status) > 50:
                self.last_status.pop(next(iter(self.last_status)))
            await bus.close()
        peers = [pc for pc, peer in self.peers.items() if peer.session_id == identifier]
        for pc in peers:
            if self._forget(pc):
                await pc.close()

    def status(self, identifier):
        bus = self.sessions.get(str(identifier))
        if not bus and str(identifier) in self.last_status:
            return self.last_status[str(identifier)]
        return {
            "streaming": bool(bus and not bus.closed),
            "question_audio": bool(bus and not bus.closed and bus.question_audio is not None),
            "admin_audio": bool(bus and not bus.closed and bus.admin_audio is not None),
            "processed_frames": bus.frames if bus else 0,
            "selected_frames": bus.selected if bus else 0,
            "message": bus.message if bus else "Stream stopped.",
        }

    def preview_jpeg(self, identifier):
        bus = self.sessions.get(str(identifier))
        if not bus or bus.closed:
            raise HTTPException(409, "Start the phone camera to view the preview.")
        sample = bus.preview_frame
        if sample and time.monotonic() - sample[0] <= 3:
            return sample[1]
        return None

    async def capture_photo(self, identifier):
        bus = self.sessions.get(str(identifier))
        photo = await bus.next_photo() if bus else None
        if photo is None:
            raise HTTPException(409, "Camera photo unavailable. Point the camera at the text and try again.")
        return photo

    async def close(self):
        for identifier in list(self.sessions):
            await self.stop(identifier)
