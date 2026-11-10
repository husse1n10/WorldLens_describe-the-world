"""Synthesize short sign readings with the optional local Piper installation."""

import asyncio
import base64
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory

VOICES = {"en": "en_US-lessac-medium", "fr": "fr_FR-siwis-medium"}
MAX_TEXT = 400
MAX_WAV = 2 * 1024 * 1024


async def sign_audio(directory: Path, language: str, text: str) -> str | None:
    if language not in VOICES or not 0 < len(text) <= MAX_TEXT:
        return None

    directory = directory.resolve()
    model = directory / f"{VOICES[language]}.onnx"
    try:
        with TemporaryDirectory(prefix="worldlens-voice-") as temporary:
            output = Path(temporary) / "sign.wav"
            process = await asyncio.create_subprocess_exec(
                str(directory / ".venv/bin/python"), "-m", "piper",
                "-m", str(model), "-f", str(output), cwd=directory,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.wait_for(process.communicate(text.encode("utf-8")), timeout=5)
            finally:
                if process.returncode is None:
                    with suppress(ProcessLookupError):
                        process.kill()
                    await process.wait()
            if process.returncode != 0:
                return None
            with output.open("rb") as handle:
                audio = handle.read(MAX_WAV + 1)
    except (OSError, TimeoutError):
        return None

    if 44 < len(audio) <= MAX_WAV and audio[:4] == b"RIFF" and audio[8:12] == b"WAVE":
        return base64.b64encode(audio).decode("ascii")
    return None
