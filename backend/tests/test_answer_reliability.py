"""Controlled model-output regressions, not a real-camera accuracy benchmark."""

import json
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from conftest import submit
from PIL import Image
from test_api import complete
from test_providers import config

from app.answer_policy import MESSAGES, PIPELINE_REVISION, question_intent, words
from app.assistance import enrich_scene, scene_speech
from app.local_models import LocalModels
from app.models import Analysis
from app.providers import InferenceProvider
from app.schemas import OcrRegion, ScanOptions, SceneResult


def region(text="10", score=0.99):
    return OcrRegion(text=text, score=score, box=[[1.0, 1.0], [20.0, 1.0], [20.0, 15.0], [1.0, 15.0]], engine_version="test-stub")


@pytest.fixture
def local(tmp_path, monkeypatch):
    models = LocalModels(SimpleNamespace(ai_mode="local", model_cache=tmp_path, inference_threads=2))
    path = tmp_path / "fixture.png"
    Image.new("RGB", (64, 48), (12, 34, 56)).save(path)
    monkeypatch.setattr(models, "translate", lambda text, source, target: text)
    monkeypatch.setattr(models, "_ocr", lambda image: [region()])
    yield models, path
    models.pool.shutdown(wait=True)


@pytest.mark.parametrize("caption", [
    "A twenty-dollar bill is on the table.", "The banknote is worth 20 dollars.",
    'The poster reads "Billy Elliot".', "A poster says Beer.",
    "There is a sign for Beer.", "Room 204 is visible.",
])
def test_f01_generated_values_and_writing_are_withheld(local, monkeypatch, caption):
    models, path = local
    monkeypatch.setattr(models, "_vision", lambda *args: caption)
    result = models._analyze(path, ScanOptions())
    assert result.description == MESSAGES["en"]["caption"]
    assert result.readable_text == ["10"]
    assert result.ocr_evidence[0].score == 0.99
    assert len(result.ocr_evidence[0].box) == 4
    assert result.pipeline_revision == PIPELINE_REVISION
    assert result.objects == []


def test_ordinary_description_is_retained_separately_from_ocr(local, monkeypatch):
    models, path = local
    monkeypatch.setattr(models, "_vision", lambda *args: "A clear bottle with a blue cap.")
    result = models._analyze(path, ScanOptions())
    assert result.description == "Possible observation: A clear bottle with a blue cap."
    assert result.readable_text == ["10"]


@pytest.mark.parametrize('mode', ['describe', 'find'])
def test_one_bounded_retry_recovers_physical_features_instead_of_generated_writing(local, monkeypatch, mode):
    models, path = local
    outputs = iter(['The sign reads "Hello".', 'A rectangular white sign is mounted on a wall.'])
    prompts = []

    def vision(_path, prompt):
        prompts.append(prompt)
        return next(outputs)

    monkeypatch.setattr(models, '_vision', vision)
    result = models._analyze(path, ScanOptions(mode=mode, target='sign' if mode == 'find' else ''))
    assert len(prompts) == 2 and 'Correction:' in prompts[1]
    assert 'rectangular white sign' in result.description
    assert result.readable_text == ['10'] and 'Hello' not in result.description
    if mode == 'find':
        assert result.find_result.status == 'found'


def test_analysis_retry_is_bounded_and_does_not_upgrade_a_cautious_find_miss(local, monkeypatch):
    models, path = local
    calls = []
    monkeypatch.setattr(models, '_vision', lambda *args: calls.append(1) or 'The sign reads "Hello".')
    assert models._analyze(path, ScanOptions()).description == MESSAGES['en']['caption']
    assert len(calls) == 2
    calls.clear()
    monkeypatch.setattr(models, '_vision', lambda *args: calls.append(1) or 'I cannot reliably identify a sign in this image.')
    result = models._analyze(path, ScanOptions(mode='find', target='sign'))
    assert result.find_result.status == 'uncertain' and len(calls) == 1


@pytest.mark.parametrize("language,question", [
    ("en", "What denomination is this banknote?"),
    ("fr", "Quelle est la valeur de ce billet ?"),
])
def test_money_question_reports_ocr_without_asserting_denomination(local, monkeypatch, language, question):
    models, path = local
    monkeypatch.setattr(models, "_vision", lambda *args: pytest.fail("Money must not use a generated value"))
    result = models._answer(path, question, language)
    assert MESSAGES[language]["money"] in result
    assert "10" in result and "20" not in result


def test_no_readable_text_does_not_fall_back_to_invented_print(local, monkeypatch):
    models, path = local
    monkeypatch.setattr(models, "_ocr", lambda image: [])
    monkeypatch.setattr(models, "_vision", lambda *args: pytest.fail("Do not invent unreadable text"))
    assert models._answer(path, "Read the poster text", "en") == MESSAGES["en"]["no_text"]


@pytest.mark.parametrize("question,english,kind", [
    ("Décris la bouteille en une phrase de 5 mot.", "What does the label say?", "describe"),
    ("Décris la bouteille sans mentionner sa marque.", "Read the bottle label.", "describe"),
    ("Describe the sign without reading its text.", "Describe the sign without reading its text.", "describe"),
    ("Say what the bottle looks like.", "Say what the bottle looks like.", "describe"),
    ("Lis le texte sur l’étiquette.", "Read the label.", "read"),
    ("Lis le texte sur l’étiquette.", "Describe the bottle.", "read"),
    ("What brand is on the label?", "What brand is on the label?", "read"),
    ("How many bottles are there?", "How many bottles are there?", "visual"),
    ("What is the price on this card?", "What is the price on this card?", "value"),
    ("How much does this cost?", "How much does this cost?", "value"),
    ("Quel est le prix sur cette carte ?", "What is on this card?", "value"),
    ("Ça coûte combien ?", "How much is it?", "value"),
    ("Describe the price card.", "Describe the price card.", "describe"),
    ("Find the price card.", "Find the price card.", "find"),
    ("What color is the price card?", "What color is the price card?", "visual"),
])
def test_intent_uses_original_request_and_not_loose_keyword_matching(question, english, kind):
    assert question_intent(question, english).kind == kind


@pytest.mark.parametrize('language,question', [
    ('en', 'What is the price on this card?'),
    ('fr', 'Quel est le prix sur cette carte ?'),
])
def test_uncertain_arabic_price_uses_reading_guard_without_visual_guessing(local, monkeypatch, language, question):
    models, path = local
    monkeypatch.setattr(models, '_ocr', lambda image: [region('السعر ٥٠٠٠ ليرة')])
    reading = ('Arabic text detected, but its numbers are not reliable enough to read.' if language == 'en'
               else 'Texte arabe détecté, mais ses chiffres ne sont pas assez fiables pour être lus.')
    monkeypatch.setattr(models, '_text_readings', lambda *args: ([reading], []))
    monkeypatch.setattr(models, '_vision', lambda *args: pytest.fail('An uncertain price must not be guessed by the visual model'))
    answer = models._answer(path, question, language)
    assert answer.startswith(MESSAGES[language]['money'])
    assert reading in answer
    assert '5000' not in answer and '٥٠٠٠' not in answer


@pytest.mark.parametrize('output', ['unanswerable', 'Unanswerable.', '[N/A]', 'Answer: unknown'])
@pytest.mark.parametrize('language', ['en', 'fr'])
def test_internal_abstention_gets_bounded_retry_and_localized_fallback(local, monkeypatch, output, language):
    models, path = local
    calls = []
    monkeypatch.setattr(models, '_vision', lambda *args: calls.append(1) or output)
    # Translation must not disguise an internal English status as a real answer.
    monkeypatch.setattr(models, 'translate', lambda text, source, target:
                        'inabordable' if language == 'fr' and text == output else text)
    assert models._answer(path, 'What is in this image?', language) == MESSAGES[language]['caption']
    assert len(calls) == 2


def test_abstention_retry_can_recover_and_short_color_answers_remain_valid(local, monkeypatch):
    models, path = local
    outputs = iter(['unanswerable', 'A blue cup is on the table.'])
    monkeypatch.setattr(models, '_vision', lambda *args: next(outputs))
    assert models._answer(path, 'What is in this image?', 'en') == 'A blue cup is on the table.'
    monkeypatch.setattr(models, '_vision', lambda *args: 'blue')
    assert models._answer(path, 'What color is the cup?', 'en') == 'blue'


def test_french_bottle_request_retries_brand_only_and_checks_final_word_count(local, monkeypatch):
    models, path = local
    question = "Décris la bouteille en une phrase de 5 mot."
    translations = {
        question: "What does the label say?",  # Intentionally lossy translation.
        "Aquafina.": "L’Aquafina.",
        "A clear bottle is visible.": "Une bouteille transparente est visible.",
    }
    monkeypatch.setattr(models, "translate", lambda text, source, target: translations.get(text, text))
    monkeypatch.setattr(models, "_ocr", lambda image: [region("AQUAFINA")])
    outputs = iter(["Aquafina.", "A clear bottle is visible."])
    prompts = []

    def vision(path, prompt):
        prompts.append(prompt)
        return next(outputs)

    monkeypatch.setattr(models, "_vision", vision)
    trace = {}
    answer = models._answer(path, question, "fr", trace)
    assert answer == "Une bouteille transparente est visible."
    assert len(words(answer)) == 5
    assert len(prompts) == 2 and "exactly 5 words" in prompts[0]
    assert trace["intent"]["kind"] == "describe"
    assert trace["attempts"][0]["validation_errors"]
    assert trace["attempts"][1]["validation_errors"] == []


def test_word_count_is_validated_after_translation(local, monkeypatch):
    models, path = local
    monkeypatch.setattr(models, "translate", lambda text, source, target:
        "Une bouteille bleue est bien visible." if text == "A blue bottle is visible." else text)
    calls = []
    monkeypatch.setattr(models, "_vision", lambda *args: calls.append(1) or "A blue bottle is visible.")
    answer = models._answer(path, "Décris la bouteille en cinq mots.", "fr")
    assert answer == MESSAGES["fr"]["constraint"]
    assert len(calls) == 2  # A failed constraint is explicit; there is no blind truncation.


def test_no_brand_constraint_survives_translation_and_has_one_retry(local, monkeypatch):
    models, path = local
    original = "Décris la bouteille sans mentionner sa marque."
    monkeypatch.setattr(models, "translate", lambda text, source, target:
        "Describe the bottle." if text == original else text)
    monkeypatch.setattr(models, "_ocr", lambda image: [region("AQUAFINA")])
    prompts = []
    monkeypatch.setattr(models, "_vision", lambda path, prompt: prompts.append(prompt) or "It is an Aquafina bottle.")
    assert models._answer(path, original, "fr") == MESSAGES["fr"]["constraint"]
    assert len(prompts) == 2 and "Do not mention any brand" in prompts[0]


def test_explicit_reading_preserves_label_and_never_calls_vision(local, monkeypatch):
    models, path = local
    monkeypatch.setattr(models, "_ocr", lambda image: [region("AQUAFINA")])
    monkeypatch.setattr(models, "_vision", lambda *args: pytest.fail("Read routing should use OCR"))
    assert "AQUAFINA" in models._answer(path, "Read the label", "en")


def test_no_brand_declines_unknown_name_even_when_ocr_cannot_read_label(local, monkeypatch):
    models, path = local
    monkeypatch.setattr(models, "_ocr", lambda image: [])
    monkeypatch.setattr(models, "_vision", lambda *args: "It is an aquafina bottle.")
    assert models._answer(path, "Describe the bottle without mentioning its brand.", "en") == MESSAGES["en"]["constraint"]


def test_no_brand_accepts_plain_physical_description(local, monkeypatch):
    models, path = local
    monkeypatch.setattr(models, "_ocr", lambda image: [region("AQUAFINA")])
    monkeypatch.setattr(models, "_vision", lambda *args: "A clear bottle with a blue cap is visible.")
    assert models._answer(path, "Describe the bottle without mentioning its brand.", "en") == "A clear bottle with a blue cap is visible."


@pytest.mark.parametrize("output,status", [
    ("Yes", "uncertain"), ("No", "uncertain"),
    ("No red cup is visible behind the bottle.", "uncertain"),
    ("A red cup is partly hidden behind the bottle.", "found"),
    ("A red cup is clearly visible on the table.", "found"),
    ("There might be a red cup behind the bottle.", "uncertain"),
])
def test_find_requires_descriptive_evidence_and_never_treats_a_miss_as_absence(local, monkeypatch, output, status):
    models, path = local
    prompts = []
    monkeypatch.setattr(models, "_vision", lambda path, prompt: prompts.append(prompt) or output)
    result = enrich_scene(models._analyze(path, ScanOptions(mode="find", target="red cup")), ScanOptions(mode="find", target="red cup"))
    assert result["find_result"]["status"] == status
    assert "partly hidden" in prompts[0]
    if status == "uncertain":
        assert "partly hidden" in result["description"]
        assert result["find_result"]["detail"] == ""
        assert "No red cup" not in scene_speech(result, "full")
    else:
        assert result["description"].startswith("Possible match")


@pytest.mark.parametrize("language,negative", [("en", "No, the cup is absent."), ("fr", "Non, la tasse est absente."), ("ar", "لا يوجد كوب.")])
@pytest.mark.parametrize("status", ["found", "not_seen", "uncertain"])
def test_find_display_and_all_speech_styles_discard_conflicting_negative_prose(language, negative, status):
    scene = SceneResult(description=negative, find_result={"status": status, "detail": negative, "positions": ["left"]})
    result = enrich_scene(scene, ScanOptions(mode="find", target="cup", language=language))
    assert result["find_result"]["status"] != "found"
    assert result["find_result"]["detail"] == "" and result["find_result"]["positions"] == []
    for style in ("full", "brief", "alerts"):
        assert negative not in scene_speech(result, style)
    assert result["description"] == result["find_result"]["message"]


def test_ocr_keeps_region_and_score_filters_bad_entries_and_passes_bgr(tmp_path):
    models = LocalModels(SimpleNamespace())
    box = [[1, 1], [20, 1], [20, 15], [1, 15]]

    def ocr(array):
        assert array[0, 0].tolist() == [56, 34, 12]
        return ([
            [box, "10", 0.98], [box, "20", 0.64], [box, "guess", float("nan")],
            [[], "bad-box", 0.99], [box, "", 0.99], [box, "TOTAL 27.5$", 0.97],
        ], None)

    models.ocr = ocr
    try:
        result = models._ocr(Image.fromarray(np.full((48, 64, 3), [12, 34, 56], dtype=np.uint8)))
        assert [r.text for r in result] == ["10", "TOTAL 27.5$"]
        assert result[0].box == [[1.0, 1.0], [20.0, 1.0], [20.0, 15.0], [1.0, 15.0]]
        assert result[0].engine == "rapidocr-onnxruntime" and result[0].engine_version
    finally:
        models.pool.shutdown(wait=True)


def test_ocr_metadata_is_stored_with_frame_and_removed_on_revocation(env, image_bytes, monkeypatch):
    app, client, _ = env

    async def analyzed(*args):
        return SceneResult(description="Possible bottle.", readable_text=["10"], ocr_evidence=[region()], pipeline_revision="evidence-0.4.2")

    monkeypatch.setattr(app.state.provider, "analyze", analyzed)
    frame = submit(client, image_bytes).json()
    complete(app)
    saved = client.get("/analyses/" + frame["id"]).json()["result"]
    assert saved["ocr_evidence"][0]["text"] == "10"
    assert saved["ocr_evidence"][0]["score"] == 0.99
    assert client.delete("/sessions/" + frame["session_id"]).status_code == 200
    with app.state.factory() as db:
        assert db.get(Analysis, frame["id"]) is None


def test_french_answer_playback_uses_saved_language_for_intro(env, image_bytes):
    app, client, _ = env
    frame = submit(client, image_bytes).json()
    complete(app)
    answer = client.post("/questions", json={"analysis_id": frame["id"], "question": "Décris la bouteille.", "language": "fr"}).json()
    speech = client.post("/speech-text", json={"question_id": answer["id"], "language": "en"}).json()["text"]
    assert speech.startswith("Réponse concernant") and answer["answer"] in speech


@pytest.mark.asyncio
async def test_remote_model_cannot_assert_measured_ocr_evidence(tmp_path):
    path = tmp_path / "fixture.jpg"
    path.write_bytes(b"mock-image")

    def reply(request):
        assert '"ocr_evidence"' not in json.loads(request.content)["messages"][0]["content"]
        invented = SceneResult(description="A bottle.", readable_text=["10"], ocr_evidence=[region()], pipeline_revision="made-up")
        return httpx.Response(200, json={"choices": [{"message": {"content": invented.model_dump_json()}}]})

    provider = InferenceProvider(config(), httpx.MockTransport(reply))
    try:
        result = await provider.analyze(path)
        assert result.ocr_evidence == [] and result.pipeline_revision == "remote-unverified"
    finally:
        await provider.close()
