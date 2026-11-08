import asyncio
import io
import json

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError
from test_providers import config

from app.media import normalize_image
from app.providers import InferenceProvider, ProviderError
from app.schemas import SceneResult


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:80@evil.example/v1",
        "https://user:secret@host/v1",
        "https:///missing-host",
        "https://host/v1?key=secret",
        "https://host/#x",
        "http://remote.example/v1",
        "https://host:99999/v1",
    ],
)
def test_provider_url_validation(url):
    cfg = config().model_dump()
    cfg["vlm_base_url"] = url
    with pytest.raises(ValidationError):
        type(config())(_env_file=None, **cfg)


@pytest.mark.parametrize(
    "sign",
    [
        {"meaning": "staff only", "restriction": "false"},
        {"meaning": "staff only", "confidence": 0.99},
        {"meaning": "staff only", "uncertain": 0},
    ],
)
def test_nested_schema_is_strict(sign):
    with pytest.raises(ValidationError):
        SceneResult(description="Scene", signs=[sign])


@pytest.mark.parametrize("status", [401, 429, 500, 302])
@pytest.mark.asyncio
async def test_provider_errors_do_not_leak_response_or_key(status):
    provider = InferenceProvider(
        config(), httpx.MockTransport(lambda r: httpx.Response(status, text="secret-provider-response"))
    )
    with pytest.raises(ProviderError) as exc:
        await provider._post("https://example.invalid", "/test", "secret-key")
    assert "secret" not in str(exc.value)
    await provider.close()


@pytest.mark.asyncio
async def test_provider_response_size_is_bounded():
    provider = InferenceProvider(
        config(), httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * 100000))
    )
    with pytest.raises(ProviderError, match="size limit"):
        await provider._post("https://example.invalid", "/test", "", max_bytes=1000)
    await provider.close()


@pytest.mark.asyncio
async def test_total_timeout_covers_slow_stream():
    class SlowStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(10):
                await asyncio.sleep(0.02)
                yield b"x"

    cfg = config().model_copy(update={"provider_timeout_seconds": 0.04})
    provider = InferenceProvider(cfg, httpx.MockTransport(lambda r: httpx.Response(200, stream=SlowStream())))
    with pytest.raises(ProviderError, match="timed out"):
        await provider._post("https://example.invalid", "/test", "")
    await provider.close()


@pytest.mark.asyncio
async def test_missing_image_is_safe_failure(tmp_path):
    provider = InferenceProvider(config())
    with pytest.raises(ProviderError, match="no longer available"):
        await provider.analyze(tmp_path / "gone.jpg")
    await provider.close()


@pytest.mark.asyncio
async def test_fenced_json_is_accepted(tmp_path):
    path = tmp_path / "image.jpg"
    path.write_bytes(b"fixture")
    body = "```json\n" + json.dumps({"description": "A door."}) + "\n```"
    provider = InferenceProvider(
        config(),
        httpx.MockTransport(
            lambda r: httpx.Response(200, json={"choices": [{"message": {"content": body}}]})
        ),
    )
    assert (await provider.analyze(path)).description == "A door."
    await provider.close()


@pytest.mark.parametrize("kind", ["GIF", "BMP"])
def test_unsupported_image_formats(kind):
    data = io.BytesIO()
    Image.new("RGB", (20, 20)).save(data, kind)
    with pytest.raises(ValueError, match="JPEG, PNG or WebP"):
        normalize_image(data.getvalue())


def test_pixel_bomb_fails_before_decode(monkeypatch):
    data = io.BytesIO()
    Image.new("RGB", (200, 200)).save(data, "PNG")
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(ValueError, match="too large"):
        normalize_image(data.getvalue())


def test_exif_orientation_is_applied():
    image = Image.new("RGB", (20, 40))
    exif = image.getexif()
    exif[274] = 6
    data = io.BytesIO()
    image.save(data, "JPEG", exif=exif)
    output = Image.open(io.BytesIO(normalize_image(data.getvalue())))
    assert output.size == (40, 20) and not output.getexif()


@pytest.mark.asyncio
async def test_remote_voice_contracts():
    cfg = config().model_copy(
        update={
            "stt_base_url": "https://voice.example/v1",
            "stt_model": "whisper",
            "tts_base_url": "https://voice.example/v1",
            "tts_model": "kokoro",
        }
    )

    def handle(r):
        if r.url.path.endswith("transcriptions"):
            assert (
                b'filename="question.wav"' in r.content
                and b"wav-fixture" in r.content
                and b"whisper" in r.content
            )
            return httpx.Response(200, json={"text": " What is in front? "})
        payload = json.loads(r.content)
        assert (
            payload["response_format"] == "mp3"
            and payload["model"] == "kokoro"
            and payload["input"] == "Recorded image. A door."
        )
        return httpx.Response(200, content=b"ID3-fixture", headers={"content-type": "audio/mpeg"})

    provider = InferenceProvider(cfg, httpx.MockTransport(handle))
    assert await provider.transcribe(b"wav-fixture") == "What is in front?"
    assert await provider.speak("Recorded image. A door.") == b"ID3-fixture"
    await provider.close()


@pytest.mark.parametrize("response", [{"text": ""}, {"text": None}, {}])
@pytest.mark.asyncio
async def test_bad_transcription_is_failure(response):
    cfg = config().model_copy(update={"stt_base_url": "https://voice.example/v1", "stt_model": "whisper"})
    provider = InferenceProvider(cfg, httpx.MockTransport(lambda r: httpx.Response(200, json=response)))
    with pytest.raises(ProviderError, match="No speech"):
        await provider.transcribe(b"wav")
    await provider.close()


@pytest.mark.asyncio
async def test_json_cannot_be_played_as_audio():
    cfg = config().model_copy(update={"tts_base_url": "https://voice.example/v1", "tts_model": "kokoro"})
    provider = InferenceProvider(
        cfg, httpx.MockTransport(lambda r: httpx.Response(200, json={"error": "bad"}))
    )
    with pytest.raises(ProviderError, match="invalid audio"):
        await provider.speak("Hello")
    await provider.close()
