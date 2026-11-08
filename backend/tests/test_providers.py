import io
import json

import httpx
import pytest
from PIL import Image

from app.config import Settings
from app.media import normalize_image
from app.providers import InferenceProvider, ProviderError
from app.schemas import SceneResult
from app.worker import restriction_alerts


def config():
    return Settings(
        _env_file=None,
        database_url="mysql+mysqlconnector://x:x@localhost/world_test",
        app_token="a" * 40,
        ai_mode="remote",
        vlm_base_url="https://inference.example/v1",
        vlm_model="open-model",
    )


@pytest.mark.asyncio
async def test_adapter_sends_image_and_validates_scene(tmp_path):
    image = tmp_path / "frame.jpg"
    image.write_bytes(b"image-fixture")
    scene = SceneResult(
        description="A closed door.",
        signs=[
            {"text": "Staff only", "meaning": "Restricted entry", "restriction": True, "uncertain": False}
        ],
    ).model_dump()

    def handle(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/chat/completions"
        assert body["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(scene)}}]})

    provider = InferenceProvider(config(), httpx.MockTransport(handle))
    parsed = await provider.analyze(image)
    assert parsed.description == "A closed door."
    alerts = restriction_alerts(parsed.model_dump())
    assert len(alerts) == 1 and "cannot confirm" in alerts[0]["message"]
    await provider.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("body", ["not json", '{"description":"ok","invented_confidence":0.99}'])
async def test_bad_model_output_is_failure(tmp_path, body):
    image = tmp_path / "frame.jpg"
    image.write_bytes(b"x")
    provider = InferenceProvider(
        config(),
        httpx.MockTransport(
            lambda request: httpx.Response(200, json={"choices": [{"message": {"content": body}}]})
        ),
    )
    with pytest.raises(ProviderError, match="schema"):
        await provider.analyze(image)
    await provider.close()


def test_uncertain_sign_is_not_assertive_alert():
    result = SceneResult(
        description="A blurry sign.",
        signs=[{"meaning": "Possibly restricted", "restriction": True, "uncertain": True}],
    )
    assert restriction_alerts(result.model_dump()) == []


def test_image_is_resized_and_metadata_removed():
    image = Image.new("RGB", (2000, 1500))
    exif = image.getexif()
    exif[270] = "private location"
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif)
    normalized = Image.open(io.BytesIO(normalize_image(out.getvalue())))
    assert max(normalized.size) == 1280 and not normalized.getexif()


def test_mysql_and_strong_token_required():
    with pytest.raises(ValueError):
        Settings(_env_file=None, database_url="postgresql://not-supported", app_token="a" * 40)
    with pytest.raises(ValueError):
        Settings(_env_file=None, database_url="mysql+mysqlconnector://x@localhost/x", app_token="weak")
