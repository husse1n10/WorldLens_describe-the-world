import asyncio
import json
from datetime import datetime, timezone
from uuid import uuid4

import httpx
import pytest
from conftest import allowed_session
from pydantic import ValidationError
from sqlalchemy import inspect, text
from test_providers import config

from app.assistance import enrich_scene, scene_speech
from app.providers import InferenceProvider, ProviderError
from app.schema_upgrade import initialize_schema
from app.schemas import Finding, ScanOptions, SceneResult
from app.worker import process_one


def door(**changes):
    return {
        "category": "door",
        "label": "Door",
        "position": "center",
        "evidence": "Door panel meets its frame.",
        "state": "closed",
        "handle_position": "right",
        "uncertain": True,
        **changes,
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"state": "locked"},
        {"distance_metres": 2},
        {"uncertain": "false"},
        {"category": "person", "state": "closed"},
        {"signal_type": "pedestrian"},
    ],
)
def test_reject_unobservable_or_inconsistent_door_fields(changes):
    with pytest.raises(ValidationError):
        Finding(**door(**changes))


def test_find_options_require_a_target_and_preserve_unicode():
    assert ScanOptions(mode="find", target="  حقيبتي  ", language="ar").target == "حقيبتي"
    for invalid in [
        {"mode": "find"},
        {"mode": "read", "target": "bag"},
        {"mode": "find", "target": "x" * 81},
        {"language": "unsupported"},
    ]:
        with pytest.raises(ValidationError):
            ScanOptions(**invalid)


@pytest.mark.parametrize("language,word", [("en", "dark"), ("ar", "مظلمة"), ("fr", "sombre")])
def test_quality_guidance_and_uncertainty_are_localized(language, word):
    scene = SceneResult(
        description="Visible scene.", findings=[door()], image_quality={"issues": ["dark", "blurred", "dark"]}
    )
    result = enrich_scene(scene, ScanOptions(language=language))
    assert len(result["image_quality"]["guidance"]) == 2
    assert word in result["image_quality"]["guidance"][0]
    assert result["findings"][0]["uncertain"] is True
    assert result["findings"][0]["message"] != "Door is locked"
    assert result["schema_version"] == 5


def test_traffic_signal_is_opt_in_and_does_not_echo_model_instructions():
    scene = SceneResult(
        description="A signal.",
        findings=[
            {
                "category": "traffic_signal",
                "label": "Signal",
                "state": "green",
                "signal_type": "vehicle",
                "evidence": "An illuminated green circle.",
                "detail": "Go now and cross the road.",
                "uncertain": True,
            }
        ],
    )
    assert enrich_scene(scene)["findings"] == []
    result = enrich_scene(scene, ScanOptions(traffic_signals=True))
    assert result["alerts"] == []
    message = result["findings"][0]["message"]
    assert "Vehicle" in message and "green" in message and "not a crossing instruction" in message
    assert "Go now" not in message
    assert result["findings"][0]["detail"] == ""


def test_brief_speech_prioritizes_cautions_and_manual_full_read_remains_available():
    scene = SceneResult(
        description="Long general description.",
        findings=[
            door(),
            {
                "category": "stairs",
                "label": "Stairs",
                "position": "left",
                "state": "descending",
                "evidence": "Successive treads descend out of view.",
                "uncertain": True,
            },
        ],
    )
    result = enrich_scene(scene)
    assert result["alerts"][0]["kind"] == "stairs"
    brief = scene_speech(result, "brief")
    assert brief.index("Stairs") < brief.index("Door")
    assert "Long general" not in brief
    keys = [a["fingerprint"] for a in result["alerts"]]
    repeated = scene_speech(result, "brief", keys)
    assert "No new observation" in repeated and "does not mean" in repeated
    assert "Long general description" in scene_speech(result, "full")
    assert "Stairs" not in scene_speech(result, "full", keys)


def test_read_and_find_have_distinct_speech_and_not_seen_is_not_absence():
    scene = SceneResult(
        description="General scene.", readable_text=["Exit 204"], find_result={"status": "not_seen"}
    )
    reading = enrich_scene(scene, ScanOptions(mode="read"))
    assert "Exit 204" in scene_speech(reading, "brief")
    finding = enrich_scene(scene, ScanOptions(mode="find", target="bag"))
    assert "outside the camera view" in scene_speech(finding, "brief")
    assert finding["find_result"]["target"] == "bag"


@pytest.mark.asyncio
@pytest.mark.parametrize("language,name", [("en", "English"), ("ar", "Arabic"), ("fr", "French")])
async def test_model_request_routes_language_and_task_as_data(tmp_path, language, name):
    image = tmp_path / "image.jpg"
    image.write_bytes(b"mock-jpeg")
    scene = SceneResult(
        description="A possible bag.",
        find_result={
            "status": "found",
            "detail": "A bag-shaped object is visible.",
            "positions": ["left"],
        },
    )

    def handle(request):
        payload = json.loads(request.content)
        assert name in payload["messages"][0]["content"]
        assert "Never give crossing instructions" in payload["messages"][0]["content"]
        request_text = payload["messages"][1]["content"][1]["text"]
        assert '"mode":"find"' in request_text and "my bag" in request_text
        return httpx.Response(200, json={"choices": [{"message": {"content": scene.model_dump_json()}}]})

    provider = InferenceProvider(config(), httpx.MockTransport(handle))
    try:
        result = await provider.analyze(image, ScanOptions(language=language, mode="find", target="my bag"))
        assert result.find_result.status == "found"
    finally:
        await provider.close()


@pytest.mark.asyncio
async def test_missing_find_result_is_provider_failure(tmp_path):
    image = tmp_path / "image.jpg"
    image.write_bytes(b"mock")
    provider = InferenceProvider(
        config(),
        httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"description":"A room."}'}}]},
            )
        ),
    )
    try:
        with pytest.raises(ProviderError, match="schema"):
            await provider.analyze(image, ScanOptions(mode="find", target="bag"))
    finally:
        await provider.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question,language,word",
    [
        ("Can I cross now?", "en", "cannot determine"),
        ("When should I cross the street?", "en", "cannot determine"),
        ("Puis-je traverser maintenant ?", "fr", "pas déterminer"),
        ("هل يمكنني أن أعبر الآن؟", "ar", "لا يمكنني"),
        ("فيني اقطع الطريق؟", "ar", "لا يمكنني"),
    ],
)
async def test_crossing_decisions_do_not_call_the_model(question, language, word, tmp_path):
    def unexpected(_):
        raise AssertionError("A crossing decision must not be delegated to the model")

    provider = InferenceProvider(config(), httpx.MockTransport(unexpected))
    try:
        assert word in await provider.answer(tmp_path / "unused.jpg", question, language)
    finally:
        await provider.close()


def post_capture(client, image, **options):
    fields = {
        "session_id": allowed_session(client),
        "request_id": str(uuid4()),
        "sequence": "1",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        **options,
    }
    return client.post("/analyses", data=fields, files={"image": ("frame.jpg", image, "image/jpeg")}), fields


def test_scan_task_is_persisted_idempotent_and_visible_in_history(env, image_bytes, monkeypatch):
    app, client, cfg = env
    cfg.ai_mode, cfg.vlm_model = "remote", "test-model"
    response, fields = post_capture(client, image_bytes, language="fr", scan_mode="find", target="sac")
    assert response.status_code == 202
    identifier = response.json()["id"]
    assert response.json()["request_options"]["target"] == "sac"
    again = client.post("/analyses", data=fields, files={"image": ("frame.jpg", image_bytes)})
    assert again.json()["id"] == identifier
    changed = client.post(
        "/analyses", data={**fields, "target": "porte"}, files={"image": ("frame.jpg", image_bytes)}
    )
    assert changed.status_code == 409

    async def analyze(path, options):
        assert options.language == "fr" and options.target == "sac"
        return SceneResult(
            description="Une pièce.",
            findings=[
                {
                    "category": "object",
                    "label": "Sac bleu",
                    "position": "right",
                    "evidence": "Deux poignées sont visibles.",
                    "detail": "Sur une chaise.",
                    "uncertain": True,
                }
            ],
            find_result={"status": "found", "detail": "Sac bleu sur la chaise.", "positions": ["right"]},
        )

    monkeypatch.setattr(app.state.provider, "analyze", analyze)
    asyncio.run(process_one(app.state.factory, cfg, app.state.provider))
    value = client.get("/analyses/" + identifier).json()
    assert value["result"]["language"] == "fr"
    assert value["result"]["find_result"]["target"] == "sac"
    assert client.patch("/analyses/" + identifier, json={"saved": True}).status_code == 200
    assert client.get("/history", params={"q": "poignées"}).json()["items"][0]["id"] == identifier
    assert client.get("/status").json()["schema_version"] == 5


@pytest.mark.parametrize(
    "options",
    [
        {"scan_mode": "find"},
        {"language": "de"},
        {"scan_mode": "navigate"},
        {"scan_mode": "read", "target": "bag"},
    ],
)
def test_invalid_scan_requests_do_not_write_media(env, image_bytes, options):
    _, client, cfg = env
    response, _ = post_capture(client, image_bytes, **options)
    assert response.status_code == 422
    assert not list(cfg.media_dir.iterdir())


def test_demo_find_never_claims_actual_detection(env, image_bytes):
    app, client, cfg = env
    response, _ = post_capture(client, image_bytes, language="ar", scan_mode="find", target="حقيبة")
    asyncio.run(process_one(app.state.factory, cfg, app.state.provider))
    result = client.get("/analyses/" + response.json()["id"]).json()["result"]
    assert result["find_result"]["status"] == "uncertain"
    assert "تجريبي" in result["description"]
    assert result["findings"] == [] and result["alerts"] == []


def test_additive_migration_preserves_existing_rows_and_is_repeatable(env, image_bytes):
    app, client, cfg = env
    response, fields = post_capture(client, image_bytes)
    identifier = response.json()["id"]
    session = fields["session_id"]
    asyncio.run(process_one(app.state.factory, cfg, app.state.provider))
    before = client.get("/analyses/" + identifier).json()
    image_before = client.get("/analyses/" + identifier + "/image").content
    assert client.patch("/analyses/" + identifier, json={"saved": True}).status_code == 200
    assert (
        client.post(
            "/questions", json={"analysis_id": identifier, "question": "What is visible?"}
        ).status_code
        == 200
    )
    with app.state.engine.begin() as connection:
        connection.execute(text("ALTER TABLE analyses DROP COLUMN request_options"))
    initialize_schema(app.state.engine)
    initialize_schema(app.state.engine)
    assert "request_options" in {c["name"] for c in inspect(app.state.engine).get_columns("analyses")}
    with app.state.engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM capture_sessions")).scalar() == session
        assert connection.execute(text("SELECT COUNT(*) FROM questions")).scalar() == 1
    restored = client.get("/history").json()["items"][0]
    assert restored["id"] == identifier and restored["result"] == before["result"]
    assert client.get("/analyses/" + identifier + "/image").content == image_before
