"""Relay opted-in question audio in memory to authorized dashboard listeners."""

import asyncio
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from starlette.background import BackgroundTask

from .accounts import check_session
from .consent import check_allowed


MAX_CHUNK_BYTES = 8192  # Up to 256 ms of 16 kHz, mono, signed PCM16 LE.


class QuestionAudio:
    def __init__(self):
        self.listeners = set()
        self.closed = False

    def subscribe(self):
        if len(self.listeners) >= 3:
            raise HTTPException(429, "The microphone listener limit is reached.")
        queue = asyncio.Queue(maxsize=2)
        self.listeners.add(queue)
        return queue

    def publish(self, data):
        for queue in self.listeners:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(data)

    def close(self):
        self.closed = True
        for queue in self.listeners:
            while not queue.empty():
                queue.get_nowait()
            queue.put_nowait(None)
        self.listeners.clear()


def register_question_audio(app, hub, authorize):
    path = "/sessions/{identifier}/live-question-audio"

    async def authorized_audio(identifier, actor, *, shared=False):
        await asyncio.to_thread(check_session, hub.factory, identifier, actor, shared=shared)
        await asyncio.to_thread(check_allowed, hub.factory, identifier, capture=True)
        session = hub.sessions.get(str(identifier))
        if session is None or session.closed or session.question_audio is None:
            raise HTTPException(409, "This phone has not enabled live question audio.")
        return session.question_audio

    @app.put(path, status_code=204)
    async def push_question_audio(identifier: UUID, request: Request, actor=Depends(authorize)):
        audio = await authorized_audio(identifier, actor)
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "Expected 16 kHz PCM audio.")
        data = bytearray()
        async for block in request.stream():
            if len(data) + len(block) > MAX_CHUNK_BYTES:
                raise HTTPException(413, "Audio chunk is too large.")
            data.extend(block)
        if not data or len(data) % 2:
            raise HTTPException(422, "Audio must contain whole PCM samples.")
        if not audio.closed:
            audio.publish(bytes(data))
        return Response(status_code=204)

    @app.get(path)
    async def listen_question_audio(identifier: UUID, actor=Depends(authorize)):
        audio = await authorized_audio(identifier, actor, shared=True)
        queue = audio.subscribe()

        async def unsubscribe():
            audio.listeners.discard(queue)

        async def stream():
            loop = asyncio.get_running_loop()
            next_check = loop.time()
            try:
                while not audio.closed:
                    try:
                        data = await asyncio.wait_for(queue.get(), timeout=3)
                    except TimeoutError:
                        data = b"\x00\x00"  # Keep the response open between questions.
                    if data is None or audio.closed:
                        return
                    if loop.time() >= next_check:
                        if not await asyncio.to_thread(hub.accounts.active, actor) or audio.closed:
                            return
                        next_check = loop.time() + 1
                    yield data
            finally:
                await unsubscribe()

        return StreamingResponse(
            stream(), media_type="application/octet-stream",
            headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"},
            background=BackgroundTask(unsubscribe),
        )
