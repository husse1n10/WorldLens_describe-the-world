"""Forward the active administrator microphone to a consenting phone."""

import asyncio
from fractions import Fraction

from aiortc import AudioStreamTrack
from aiortc.mediastreams import MediaStreamError
from av import AudioResampler


class AdminAudioTrack(AudioStreamTrack):
    def __init__(self):
        super().__init__()
        self.frames = asyncio.Queue(maxsize=3)
        self.reader = None
        self.next_timestamp = 0
        self.started_at = None

    def listen(self, track):
        self.mute()
        self.reader = asyncio.create_task(self._read(track))

    async def _read(self, track):
        resampler = AudioResampler(format="s16", layout="mono", rate=48000, frame_size=960)
        try:
            while True:
                for frame in resampler.resample(await track.recv()):
                    if self.frames.full():
                        self.frames.get_nowait()
                    self.frames.put_nowait(frame)
        except MediaStreamError:
            pass

    async def recv(self):
        if self.readyState != "live":
            raise MediaStreamError
        frame = await self.frames.get()
        if frame is None:
            raise MediaStreamError
        now = asyncio.get_running_loop().time()
        if self.started_at is None:
            self.started_at = now
        frame.pts = max(self.next_timestamp, int((now - self.started_at) * 48000))
        frame.time_base = Fraction(1, 48000)
        self.next_timestamp = frame.pts + frame.samples
        return frame

    def mute(self):
        if self.reader:
            self.reader.cancel()
            self.reader = None
        while not self.frames.empty():
            self.frames.get_nowait()

    def stop(self):
        if self.readyState == "live":
            super().stop()
            self.mute()
            self.frames.put_nowait(None)
