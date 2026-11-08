"""Arabic camera text stays evidence; answer/UI languages remain English/French."""

import hashlib
import importlib.util
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app.answer_policy import PIPELINE_REVISION
from app.arabic_text import (
    OCR_REVISION,
    TRANSLATION_REVISION,
    ArabicReader,
    has_arabic,
    line_boxes,
    merge_evidence,
    translation_is_usable,
)
from app.local_models import LocalModels
from app.memory import rank_candidates
from app.models import Analysis, utcnow
from app.schemas import OcrRegion, ScanOptions, SceneResult


def region(text="ممنوع الدخول", box=None):
    return OcrRegion(
        text=text,
        score=0.98,
        box=box or [[0, 0], [180, 0], [180, 45], [0, 45]],
        engine="rapidocr-arabic",
        engine_version="3.10.0",
        model_revision=OCR_REVISION,
    )


@pytest.fixture
def local(tmp_path):
    models = LocalModels(
        SimpleNamespace(ai_mode="local", model_cache=tmp_path, inference_threads=2, arabic_text_enabled=True)
    )
    yield models
    models.pool.shutdown(wait=True)


def test_joined_arabic_pieces_keep_separate_rows_and_distant_columns():
    boxes = [
        [[0, 0], [80, 0], [80, 40], [0, 40]],
        [[90, 4], [170, 4], [170, 38], [90, 38]],
        [[0, 100], [80, 100], [80, 140], [0, 140]],
        [[700, 0], [800, 0], [800, 40], [700, 40]],
    ]
    groups = line_boxes(boxes)
    assert len(groups) == 3 and (0.0, 0.0, 170.0, 40.0) in groups


def test_arabic_replaces_overlapping_legacy_gibberish_but_keeps_other_text():
    latin = [
        OcrRegion(text="wrong", score=0.9, box=[[0, 0], [50, 0], [50, 40], [0, 40]], engine_version="test"),
        OcrRegion(
            text="EXIT", score=0.9, box=[[300, 0], [350, 0], [350, 40], [300, 40]], engine_version="test"
        ),
    ]
    assert {r.text for r in merge_evidence(latin, [region()])} == {"ممنوع الدخول", "EXIT"}
    assert not has_arabic("EXIT ٢٠٤") and has_arabic("غرفة ٢٠٤")


@pytest.mark.parametrize(
    "source,text,language,accepted",
    [
        ("غرفة ٢٠٤", "Room 204", "en", True),
        ("غرفة ٢٠٤", "Room 205", "en", False),
        ("السعر ٥٠٠٠", "Price 500", "en", False),
        ("ممنوع الدخول", "Entry allowed", "en", False),
        ("ممنوع الدخول", "No entry", "en", True),
        ("ممنوع الدخول", "Entrée interdite", "fr", True),
        ("ممنوع الدخول", "Entrée autorisée", "fr", False),
        ("صيدلية", "صيدلية", "en", False),
        ("صيدلية", "", "en", False),
    ],
)
def test_translation_abstains_on_changed_numbers_script_or_dropped_prohibition(
    source, text, language, accepted
):
    assert translation_is_usable(source, text, language) is accepted


def test_reading_stores_source_but_outputs_labeled_english_or_french(local, monkeypatch):
    monkeypatch.setattr(
        local,
        "translate",
        lambda text, source, target: {("ar", "en"): "No entry", ("en", "fr"): "Entrée interdite"}.get(
            (source, target), text
        ),
    )
    lines, entries = local._text_readings([region()], "fr")
    assert lines == ["Traduction de l’arabe (peut contenir des erreurs) : Entrée interdite"]
    assert entries[0].source_text == "ممنوع الدخول" and entries[0].english == "No entry"
    assert entries[0].language == "fr" and entries[0].model_revision == TRANSLATION_REVISION


def test_unreliable_translation_never_reaches_search_metadata(local, monkeypatch):
    monkeypatch.setattr(local, "translate", lambda *_: "Entry permitted")
    lines, entries = local._text_readings([region()], "en")
    assert "could not translate" in lines[0] and not entries


def test_missing_arabic_translation_gives_optional_model_install_command(local):
    from app.providers import ProviderError

    with pytest.raises(ProviderError, match="--only arabic-ocr ar-en"):
        local.translate("صيدلية", "ar", "en")


def test_telemetry_is_disabled_before_any_model_runtime_import():
    import os
    import subprocess
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import app, os, sys; assert os.environ['ORT_DISABLE_TELEMETRY'] == '1'; assert os.environ['HF_HUB_DISABLE_TELEMETRY'] == '1'; assert 'onnxruntime' not in sys.modules",
        ],
        cwd=Path(__file__).parents[1],
        env={**os.environ, "ORT_DISABLE_TELEMETRY": "0", "HF_HUB_DISABLE_TELEMETRY": "0"},
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_numeric_arabic_is_withheld_even_when_models_agree_on_wrong_digits(local, monkeypatch):
    monkeypatch.setattr(
        local, "translate", lambda *_: pytest.fail("Unverified Arabic number reached translation")
    )
    lines, entries = local._text_readings([region("غرفة ٢٤")], "en")
    assert "numbers are not reliable" in lines[0] and not entries
    assert "24" not in lines[0] and "٢٤" not in lines[0]
    value = {
        "id": "numeric",
        "captured_at": "2026-11-07T10:00:00Z",
        "result": {"readable_text": lines, "ocr_evidence": [region("غرفة ٢٤").model_dump()]},
    }
    assert rank_candidates([value], "٢٤") == []


def test_unstable_arabic_does_not_fall_back_to_overlapping_legacy_gibberish():
    r = OcrRegion(text="wrong", score=0.9, box=[[0, 0], [80, 0], [80, 40], [0, 40]], engine_version="test")
    assert merge_evidence([r], [], [r.box]) == []


@pytest.mark.parametrize("second,accepted", [("ممنوع الدخول", True), ("ممنوع الدخ", False)])
def test_two_crop_readings_must_agree_before_arabic_is_accepted(second, accepted):
    reader = object.__new__(ArabicReader)
    replies = iter(
        [
            SimpleNamespace(boxes=[[[10, 10], [190, 10], [190, 60], [10, 60]]]),
            SimpleNamespace(txts=["ممنوع الدخول"], scores=[0.98]),
            SimpleNamespace(txts=[second], scores=[0.98]),
        ]
    )
    reader.engine = lambda *args, **kwargs: next(replies)
    result = reader.read(Image.new("RGB", (220, 100), "white"))
    assert bool(result) is accepted and bool(reader.uncertain_boxes) is not accepted


def test_stable_whole_line_uses_verified_word_box_without_erasing_adjacent_english():
    reader = object.__new__(ArabicReader)
    arabic_box = [[180, 10], [300, 10], [300, 50], [180, 50]]
    latin_box = [[10, 10], [150, 10], [150, 50], [10, 50]]
    replies = iter(
        [SimpleNamespace(boxes=[arabic_box, latin_box])]
        + [
            SimpleNamespace(txts=[text], scores=[0.98])
            for text in ["صيدلية", "صيدلية", "صيدلية", "صيدلية", "Pharmacy", "Pharmacy"]
        ]
    )
    reader.engine = lambda *args, **kwargs: next(replies)
    result = reader.read(Image.new("RGB", (330, 80), "white"))
    english = OcrRegion(text="Pharmacy", score=0.9, box=latin_box, engine_version="test")
    assert {r.text for r in merge_evidence([english], result)} == {"صيدلية", "Pharmacy"}
    assert result[0].box[0][0] > 150


@pytest.mark.parametrize("unstable", [False, True])
def test_long_line_fallback_never_omits_an_unstable_numeric_word(unstable):
    reader = object.__new__(ArabicReader)
    boxes = [
        [[700, 10], [900, 10], [900, 50], [700, 50]],
        [[400, 10], [690, 10], [690, 50], [400, 50]],
        [[100, 10], [390, 10], [390, 50], [100, 50]],
    ]
    # Whole-line views disagree; every detector word must then agree separately.
    texts = [
        "السعر ٥٠٠٠ ليرة",
        "السعر ٥٠٠ ليرة",
        "السعر",
        "السعر",
        "٥٠٠٠",
        "٥٠٠" if unstable else "٥٠٠٠",
        "ليرة",
        "ليرة",
    ]
    replies = iter(
        [SimpleNamespace(boxes=boxes)] + [SimpleNamespace(txts=[text], scores=[0.98]) for text in texts]
    )
    reader.engine = lambda *args, **kwargs: next(replies)
    result = reader.read(Image.new("RGB", (1000, 80), "white"))
    if unstable:
        assert not result and reader.uncertain_boxes
    else:
        assert result[0].text == "السعر ٥٠٠٠ ليرة"
        assert any(c.isdecimal() for c in result[0].text)


def test_out_of_frame_detector_region_is_ignored():
    reader = object.__new__(ArabicReader)
    reader.engine = lambda *args, **kwargs: SimpleNamespace(
        boxes=[[[500, 10], [600, 10], [600, 50], [500, 50]]]
    )
    assert reader.read(Image.new("RGB", (100, 80), "white")) == []


def test_verified_stored_translation_is_source_bound(local, monkeypatch):
    cached = dict(
        source_text="ممنوع الدخول",
        english="No entry",
        text="No entry",
        language="en",
        model_revision=TRANSLATION_REVISION,
    )
    calls = []
    monkeypatch.setattr(local, "translate", lambda text, *_: calls.append(text) or "Pharmacy")
    assert "No entry" in local._text_readings([region()], "en", [cached])[0][0]
    assert not calls
    assert "Pharmacy" in local._text_readings([region("صيدلية")], "en", [cached])[0][0]
    assert calls == ["صيدلية"]


@pytest.mark.parametrize(
    "question",
    ["What does this sign mean?", "Translate the label", "Que signifie ce panneau ?", "Lis le panneau"],
)
def test_meaning_questions_use_ocr_without_visual_model(local, tmp_path, monkeypatch, question):
    path = tmp_path / "protected.png"
    Image.new("RGB", (40, 30), "white").save(path)
    monkeypatch.setattr(local, "_ocr", lambda *_: [region()])
    monkeypatch.setattr(
        local, "translate", lambda text, source, target: "No entry" if source == "ar" else text
    )
    monkeypatch.setattr(local, "_vision", lambda *_: pytest.fail("OCR meaning sent to visual generation"))
    assert "No entry" in local._answer(path, question, "en")


def test_source_profile_and_arabic_revision_gate_ocr_reuse(local, tmp_path, monkeypatch):
    path = tmp_path / "protected.png"
    Image.new("RGB", (40, 30), "white").save(path)
    source = dict(
        path=path,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        expires_at=utcnow() + timedelta(minutes=1),
        pipeline_revision=PIPELINE_REVISION,
        ocr_profile=local._ocr_profile(),
        evidence=[region().model_dump()],
    )
    monkeypatch.setattr("app.local_models.version", lambda _: "3.10.0")
    assert local._reuse_ocr(path, source)[0].text == "ممنوع الدخول"
    source["evidence"][0]["model_revision"] = "old"
    assert local._reuse_ocr(path, source) is None
    source["evidence"][0]["model_revision"] = OCR_REVISION
    source["ocr_profile"] = "latin"
    assert local._reuse_ocr(path, source) is None


def test_english_memory_matches_translation_without_claiming_direct_ocr():
    value = {
        "id": "ar",
        "captured_at": "2026-11-07T10:00:00Z",
        "result": {
            "readable_text": ["Translation from Arabic: No entry"],
            "ocr_evidence": [region().model_dump()],
            "text_translations": [
                dict(
                    source_text="ممنوع الدخول",
                    english="No entry",
                    text="No entry",
                    language="en",
                    model_revision=TRANSLATION_REVISION,
                )
            ],
        },
    }
    result = rank_candidates([value], "entry")
    assert result[0]["retrieval"]["translated_overlap"] == 1 and result[0]["retrieval"]["ocr_overlap"] == 0
    value["result"]["text_translations"][0]["source_text"] = "unrelated"
    assert rank_candidates([value], "entry") == []


def test_read_analysis_preserves_evidence_and_response_languages(local, tmp_path, monkeypatch):
    path = tmp_path / "protected.png"
    Image.new("RGB", (40, 30), "white").save(path)
    monkeypatch.setattr(local, "_ocr", lambda *_: [region()])
    monkeypatch.setattr(
        local, "translate", lambda text, source, target: "No entry" if source == "ar" else text
    )
    result = local._analyze(path, ScanOptions(mode="read", language="en"))
    assert result.readable_text == ["Translation from Arabic (may contain errors): No entry"]
    assert result.ocr_evidence[0].text == "ممنوع الدخول" and result.ocr_profile == local._ocr_profile()
    with pytest.raises(Exception, match="Arabic inference is not validated"):
        local._analyze(path, ScanOptions(mode="read", language="ar"))


def test_downloader_rejects_bad_hash_without_overwriting_existing_model(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "download_arabic_test", Path(__file__).parents[1] / "scripts/download_models.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    import io

    directory = tmp_path / "arabic-ocr"
    directory.mkdir()
    path = directory / "detector.onnx"
    path.write_bytes(b"existing")
    monkeypatch.setattr(module, "urlopen", lambda *args, **kwargs: io.BytesIO(b"corrupt"))
    with pytest.raises(RuntimeError, match="checksum"):
        module.download_arabic_ocr(
            tmp_path,
            {
                "detector": {
                    "source": "https://example.test/model",
                    "sha256": hashlib.sha256(b"expected").hexdigest(),
                }
            },
        )
    assert path.read_bytes() == b"existing" and not path.with_suffix(".download").exists()


def test_translated_reading_reaches_speech_and_expires_with_source(env, image_bytes, monkeypatch):
    from conftest import submit
    from test_api import complete

    app, client, _ = env
    line = "Translation from Arabic (may contain errors): No entry"

    async def analyzed(*args):
        return SceneResult(
            description="Visible text.",
            readable_text=[line],
            ocr_evidence=[region()],
            ocr_profile="latin+" + OCR_REVISION,
            pipeline_revision=PIPELINE_REVISION,
            text_translations=[
                dict(
                    source_text="ممنوع الدخول",
                    english="No entry",
                    text="No entry",
                    language="en",
                    model_revision=TRANSLATION_REVISION,
                )
            ],
        )

    async def answer(*args, **kwargs):
        return line

    monkeypatch.setattr(app.state.provider, "analyze", analyzed)
    monkeypatch.setattr(app.state.provider, "answer", answer)
    frame = submit(client, image_bytes).json()
    complete(app)
    result = client.get("/analyses/" + frame["id"]).json()["result"]
    assert result["text_translations"][0]["source_text"] == "ممنوع الدخول"
    q = client.post(
        "/questions", json={"analysis_id": frame["id"], "question": "Read the sign", "language": "en"}
    ).json()
    speech = client.post("/speech-text", json={"question_id": q["id"], "language": "en"}).json()["text"]
    assert line in speech and "ممنوع" not in speech
    with app.state.factory.begin() as db:
        db.get(Analysis, frame["id"]).expires_at = utcnow() - timedelta(seconds=1)
    assert client.post("/speech-text", json={"question_id": q["id"], "language": "en"}).status_code == 404
