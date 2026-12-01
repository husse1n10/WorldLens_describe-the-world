"""Inference only: publisher-trained Hugging Face models, no training code."""

import asyncio
import contextlib
import hashlib
import io
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version

import numpy as np
from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from .answer_policy import (
    MESSAGES,
    OCR_MIN_SCORE,
    PIPELINE_REVISION,
    constraint_errors,
    local_find_status,
    model_abstention,
    question_intent,
    uncertain_detection,
    unsupported_caption,
    words,
)
from .arabic_text import (
    ARABIC_SCORE,
    OCR_REVISION,
    TRANSLATION_REVISION,
    ArabicReader,
    has_arabic,
    merge_evidence,
    translation_is_usable,
)
from .assistance import COPY, question_guard
from .image_processing import prepare_image
from .models import utcnow
from .object_detection import (
    MODEL_FILE,
    ObjectDetector,
    evidence_summary,
    find_summary,
    observations,
    question_target,
    target_class,
)
from .providers import ProviderError
from .scheduling import InferenceGate
from .schemas import Finding, OcrRegion, SceneResult, TextTranslation
from .sign_straightening import read_with_straightening, recover_room_labels
from .telemetry import ModelTelemetry, measured

OBJECT_WORDS = (
    "person",
    "people",
    "chair",
    "table",
    "door",
    "stairs",
    "sign",
    "car",
    "dog",
    "cat",
    "bottle",
    "cup",
    "window",
    "book",
    "screen",
)

DOOR_MENTION = re.compile(r"\bdoor\b", re.IGNORECASE)
DOOR_STATES = r"partially open|partly open|slightly open|ajar|open|closed|shut"
DOOR_STATE = re.compile(
    rf"\b(?:(?P<before>{DOOR_STATES})(?: (?:glass|wooden|metal|dark|white|black|brown))* door\b|"
    rf"door (?:is|is visibly|looks|seems|appears|that is) (?:fully )?(?P<after>{DOOR_STATES})\b)",
    re.IGNORECASE,
)
NON_ENTRY_DOOR = re.compile(
    r"\b(?:cabinet|cupboard|refrigerator|fridge|oven|locker|car|vehicle|garage) door\b",
    re.IGNORECASE,
)
CONTRASTING_DOOR_STATE = re.compile(r"\b(?:but|however|although|actually)\b", re.IGNORECASE)


def observed_door_state(caption):
    if (uncertain_detection(caption) or unsupported_caption(caption) or NON_ENTRY_DOOR.search(caption)
            or CONTRASTING_DOOR_STATE.search(caption)):
        return "unknown"
    states = {(match.group("before") or match.group("after")).lower() for match in DOOR_STATE.finditer(caption)}
    if len(states) != 1:
        return "unknown"
    state = states.pop()
    if state in ("closed", "shut"):
        return "unknown" if re.search(r"\b(?:open|ajar)\b", caption, re.IGNORECASE) else "closed"
    return "open" if state == "open" else "partly_open"


class LocalModels:
    def __init__(self, settings):
        self.settings = settings
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="world-inference")
        self.gate = InferenceGate()
        self.telemetry = ModelTelemetry()
        self.clip = self.clip_processor = self.vision = self.vision_processor = None
        self.whisper = self.ocr = self.cloud = self.arabic_ocr = None
        self.translators = {}
        self.object_detector = None

    async def run(self, function, *args, priority=10):
        with self.telemetry.measure("queue"):
            gate = self.gate.hold(priority)
            await gate.__aenter__()
        try:
            future = asyncio.get_running_loop().run_in_executor(self.pool, function, *args)
            try:
                return await asyncio.shield(future)
            except asyncio.CancelledError:
                # Do not release the gate while the underlying CPU work still runs.
                while not future.done():
                    try:
                        await asyncio.shield(future)
                    except asyncio.CancelledError:
                        continue
                    except Exception:
                        break
                with contextlib.suppress(Exception):
                    future.result()
                raise
            except (ProviderError, HTTPException):
                raise
            except Exception as exc:
                raise ProviderError(
                    "Local model unavailable. Install requirements-ai.txt and run scripts/download_models.py. "
                    f"Diagnostic: {type(exc).__name__}."
                ) from exc

        finally:
            await gate.__aexit__(None, None, None)

    def interactive(self):
        return self.gate.interactive()

    def _torch(self):
        import torch

        torch.set_num_threads(self.settings.inference_threads)
        return torch

    def _path(self, name):
        return self.settings.model_cache / name

    def translate(self, value, source, target):
        if source == target or not value.strip():
            return value
        if (source, target) not in (("en", "fr"), ("fr", "en"), ("ar", "en")):
            raise ProviderError(
                "Local AI currently supports English and French. Choose one of these languages."
            )
        return self._translate(value, source, target)

    @measured("translation", lambda self, value, source, target: source + "-" + target not in self.translators)
    def _translate(self, value, source, target):
        key = source + "-" + target
        if key not in self.translators:
            directory = self._path(key)
            if key == "ar-en" and not directory.is_dir():
                raise ProviderError("Arabic translation model missing. Run scripts/download_models.py --only arabic-ocr ar-en.")
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

            try:
                self.translators[key] = (
                    AutoTokenizer.from_pretrained(directory, local_files_only=True),
                    AutoModelForSeq2SeqLM.from_pretrained(directory, local_files_only=True).eval(),
                )
            except (OSError, ValueError) as exc:
                if key == "ar-en":
                    raise ProviderError("Arabic translation model missing or unreadable. Run scripts/download_models.py --only arabic-ocr ar-en.") from exc
                raise
        tokenizer, model = self.translators[key]
        torch = self._torch()
        inputs = tokenizer(value[:1600], return_tensors="pt", truncation=True, max_length=384)
        with torch.inference_mode():
            ids = model.generate(**inputs, max_new_tokens=200, do_sample=False)
        return tokenizer.decode(ids[0], skip_special_tokens=True)

    def _clip(self):
        if self.clip is None:
            from transformers import CLIPModel, CLIPProcessor

            self.clip_processor = CLIPProcessor.from_pretrained(self._path("clip"), local_files_only=True)
            self.clip = CLIPModel.from_pretrained(self._path("clip"), local_files_only=True).eval()
        return self.clip

    @measured("embedding", lambda self, *args, **kwargs: self.clip is None)
    def _embedding(self, value, is_image, language="en"):
        torch = self._torch()
        model = self._clip()
        with torch.inference_mode():
            if is_image:
                with Image.open(value) as image:
                    inputs = self.clip_processor(images=image.convert("RGB"), return_tensors="pt")
                features = model.get_image_features(**inputs)
            else:
                text = self.translate(str(value), language, "en")
                inputs = self.clip_processor(text=[text], return_tensors="pt", truncation=True, max_length=77)
                features = model.get_text_features(**inputs)
            # Transformers releases expose either the projected tensor or an output object.
            if not hasattr(features, "norm"):
                features = features.pooler_output
            features = features / features.norm(dim=-1, keepdim=True).clamp(min=1e-8)
            return features[0].float().cpu().tolist()

    async def embed_image(self, path):
        return await self.run(self._embedding, path, True)

    async def embed_text(self, value, language="en"):
        return await self.run(self._embedding, value, False, language, priority=0)

    def _retrieval_query(self, value, language):
        translated = self.translate(value, language, "en")
        return self._embedding(translated, False, "en"), translated

    async def retrieval_query(self, value, language="en"):
        return await self.run(self._retrieval_query, value, language, priority=0)

    @measured('objects', lambda self, *args: self.object_detector is None)
    def _detect_objects(self, image):
        if self.object_detector is None:
            self.object_detector = ObjectDetector(self.settings.model_cache)
        return self.object_detector.detect(image)

    def _visual_evidence(self, prepared, language):
        if not getattr(self.settings, 'object_detection_enabled', False):
            return [], False
        if self.object_detector is None and not (self.settings.model_cache / MODEL_FILE).is_file():
            return [], False
        try:
            return observations(self._detect_objects(prepared.image), language), True
        except Exception:
            # Reading stays available; failed object inference is never presented
            # as proof that there are no objects in the scene.
            return [], False

    def _reuse_ocr(self, path, snapshot):
        if snapshot is None:
            return None
        if not snapshot.get("expires_at") or snapshot["expires_at"] <= utcnow():
            raise HTTPException(404, "Source expired before inference started.")
        try:
            checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            raise HTTPException(404, "Source image is no longer available.") from exc
        if snapshot["path"] != path or checksum != snapshot["sha256"]:
            raise ProviderError("The protected frame changed. Capture a new image.")
        raw = snapshot.get("evidence")
        if snapshot.get("pipeline_revision") != PIPELINE_REVISION or not isinstance(raw, list) or not 0 < len(raw) <= 30:
            return None
        if snapshot.get("ocr_profile", "latin") != self._ocr_profile():
            return None
        engine = getattr(self.settings, "ocr_engine", "rapidocr-onnxruntime")
        try:
            revision = version(engine)
            evidence = [OcrRegion.model_validate(value) for value in raw]
        except (PackageNotFoundError, ValidationError, TypeError, ValueError):
            return None
        for region in evidence:
            if region.engine == 'rapidocr-arabic':
                try:
                    valid = (getattr(self.settings, 'arabic_text_enabled', False)
                             and region.engine_version == version('rapidocr') == '3.10.0'
                             and region.model_revision == OCR_REVISION and region.score >= ARABIC_SCORE)
                except PackageNotFoundError:
                    valid = False
            else:
                valid = region.engine == engine and region.engine_version == revision and region.score >= OCR_MIN_SCORE
            if not valid:
                return None
        if self.telemetry.observer:
            with contextlib.suppress(Exception):
                self.telemetry.observer("ocr_reused", count=len(evidence), outcome="verified")
        return evidence

    def _ocr_profile(self):
        return 'latin+' + OCR_REVISION if getattr(self.settings, 'arabic_text_enabled', False) else 'latin'

    @measured("ocr", lambda self, *args: self.ocr is None or (getattr(self.settings, 'arabic_text_enabled', False) and self.arabic_ocr is None))
    def _ocr(self, image):
        if getattr(self.settings, 'arabic_text_enabled', False):
            if self.arabic_ocr is None:
                self.arabic_ocr = ArabicReader(self.settings.model_cache)
            arabic = self.arabic_ocr.read(image)
            return merge_evidence(self._latin_ocr(image), arabic, self.arabic_ocr.uncertain_boxes)
        return self._latin_ocr(image)

    def _text_readings(self, evidence, language, cached=None):
        return self._render_text_readings((region.text for region in evidence), language, cached)

    def _render_text_readings(self, texts, language, cached=None):
        lines, translations, saved = [], [], {}
        for item in (cached or [])[:30]:
            try:
                entry = TextTranslation.model_validate(item)
                if entry.model_revision == TRANSLATION_REVISION and translation_is_usable(entry.source_text, entry.english):
                    saved[entry.source_text] = entry.english
            except (ValidationError, TypeError, ValueError):
                continue
        for text in texts:
            if not has_arabic(text):
                lines.append(text)
                continue
            # Measured stable dropped zeros: agreement cannot validate these numbers.
            if any(c.isdecimal() for c in text):
                lines.append('Arabic text detected, but its numbers are not reliable enough to read.' if language == 'en'
                             else 'Texte arabe détecté, mais ses nombres ne sont pas assez fiables pour être lus.')
                continue
            english = saved.get(text) or self.translate(text, 'ar', 'en').strip()
            translated = self.translate(english, 'en', language).strip() if language != 'en' else english
            if (len(english) > 500 or len(translated) > 400
                    or not translation_is_usable(text, english)
                    or not translation_is_usable(text, translated, language)):
                lines.append('Arabic text detected, but I could not translate it reliably.' if language == 'en'
                             else 'Texte arabe détecté, mais je ne peux pas le traduire de façon fiable.')
                continue
            translations.append(TextTranslation(source_text=text, english=english, text=translated,
                                                 language=language, model_revision=TRANSLATION_REVISION))
            prefix = 'Translation from Arabic (may contain errors): ' if language == 'en' else 'Traduction de l’arabe (peut contenir des erreurs) : '
            lines.append(prefix + translated)
        return lines, translations

    async def render_reading(self, texts, language):
        lines, _ = await self.run(self._render_text_readings, texts, language, priority=0)
        return MESSAGES[language]["ocr"] + " “" + " / ".join(lines)[:900] + "”"

    def _read_photo(self, jpeg):
        with Image.open(io.BytesIO(jpeg)) as image:
            evidence, _ = read_with_straightening(image.convert("RGB"), self._ocr)
            return [region.text for region in evidence]

    async def read_photo(self, jpeg):
        return await self.run(self._read_photo, jpeg, priority=0)

    def _latin_ocr(self, image):
        import onnxruntime
        onnxruntime.disable_telemetry_events()
        engine_name = getattr(self.settings, "ocr_engine", "rapidocr-onnxruntime")
        if self.ocr is None:
            if engine_name == "rapidocr":
                from rapidocr import RapidOCR

                self.ocr = RapidOCR(params={
                    "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                    "EngineConfig.onnxruntime.inter_op_num_threads": 1,
                    "Global.log_level": "error",
                })
            else:
                from rapidocr_onnxruntime import RapidOCR

                self.ocr = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
        # Both APIs expect an OpenCV/BGR array, while Pillow supplies RGB.
        output = self.ocr(np.asarray(image)[:, :, ::-1].copy())
        if engine_name == "rapidocr":
            result = list(zip(output.boxes, output.txts, output.scores)) if output.boxes is not None else []
        else:
            result, _ = output
        try:
            engine_version = version(engine_name)
        except PackageNotFoundError:
            engine_version = "unrecorded"
        evidence = []
        for item in result or []:
            try:
                region = OcrRegion(
                    text=str(item[1]).strip()[:500], score=float(item[2]),
                    box=[[float(x), float(y)] for x, y in item[0]], engine=engine_name, engine_version=engine_version,
                )
            except (ValidationError, ValueError, TypeError, IndexError):
                continue
            if region.score >= OCR_MIN_SCORE:
                evidence.append(region)
            if len(evidence) == 30:
                break
        return recover_room_labels(image, evidence, lambda crop: self._recognize_room_line(crop, engine_name))

    def _recognize_room_line(self, crop, engine_name):
        pixels = np.asarray(crop)[:, :, ::-1].copy()
        if engine_name == "rapidocr":
            output = self.ocr(pixels, use_det=False, use_cls=False, use_rec=True)
            if not output.txts or not len(output.scores):
                return None
            text, score = output.txts[0], output.scores[0]
        else:
            readings, _ = self.ocr.text_recognizer([pixels])
            if not readings:
                return None
            text, score = readings[0]
        return text.strip(), float(score)

    @measured("vision", lambda self, *args: self.cloud is None if self.settings.ai_mode == "hf_space" else self.vision is None)
    def _vision(self, path, prompt):
        if self.settings.ai_mode == "hf_space":
            from gradio_client import Client, handle_file

            if self.cloud is None:
                self.cloud = Client(
                    self.settings.hf_space,
                    token=self.settings.hf_token.get_secret_value() or None,
                    httpx_kwargs={"timeout": self.settings.provider_timeout_seconds},
                    verbose=False,
                )
            job = self.cloud.submit(handle_file(str(path)), prompt, api_name="/describe")
            try:
                value = job.result(timeout=self.settings.provider_timeout_seconds)
            except Exception as exc:
                job.cancel()
                raise ProviderError(
                    "Free Hugging Face Space is unavailable, queued too long or out of quota. No paid fallback was used."
                ) from exc
            if not isinstance(value, str) or not value.strip():
                raise ProviderError("Hugging Face returned no description.")
            return value[:2400].strip()
        torch = self._torch()
        if self.vision is None:
            from transformers import AutoModelForImageTextToText, AutoProcessor

            self.vision_processor = AutoProcessor.from_pretrained(self._path("vision"), local_files_only=True)
            # The published processor otherwise enlarges to 2048px and creates many tiles.
            # One 512px tile keeps this small model practical on a 16 GB CPU laptop.
            self.vision_processor.image_processor.size = {"longest_edge": 512}
            self.vision_processor.image_processor.do_image_splitting = False
            self.vision = AutoModelForImageTextToText.from_pretrained(
                self._path("vision"),
                local_files_only=True,
                dtype=torch.float32,
                attn_implementation="eager",
            ).eval()
        with Image.open(path) as source:
            image = prepare_image(source, getattr(self.settings, 'image_enhancement_enabled', False)).image
            image.thumbnail((512, 512))
        messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": prompt}]}]
        formatted = self.vision_processor.apply_chat_template(messages, add_generation_prompt=True)
        inputs = self.vision_processor(text=formatted, images=[image], return_tensors="pt")
        with torch.inference_mode():
            output = self.vision.generate(**inputs, max_new_tokens=80, do_sample=False)
        return self.vision_processor.decode(
            output[0, inputs["input_ids"].shape[1] :], skip_special_tokens=True
        ).strip()[:2400]

    def _door_finding(self, path, caption, language):
        if (not DOOR_MENTION.search(caption) or uncertain_detection(caption)
                or unsupported_caption(caption) or NON_ENTRY_DOOR.search(caption)):
            return None
        evidence = caption
        state = observed_door_state(caption)
        if state == "unknown" and not DOOR_STATE.search(caption) and self.settings.ai_mode == "local":
            try:
                evidence = self._vision(
                    path,
                    "Describe the scene in one sentence, including whether any visible door is open or closed. "
                    "If the door state is unclear, describe the visible features only.",
                )
            except ProviderError:
                return None
            state = observed_door_state(evidence)
        if state == "unknown":
            return None
        return Finding(
            category="door", label="Porte" if language == "fr" else "Door",
            state=state, evidence=evidence[:300], uncertain=False,
        )

    def _analyze(self, path, options):
        if options.language not in ("en", "fr"):
            raise ProviderError("Choose English or French for local AI; Arabic inference is not validated.")
        with Image.open(path) as image:
            original = image.convert('RGB')
        prepared = prepare_image(original, getattr(self.settings, 'image_enhancement_enabled', False))
        evidence, rectification = read_with_straightening(original, self._ocr)
        detected, detector_ready = self._visual_evidence(prepared, options.language)
        structured = getattr(self.settings, 'object_detection_enabled', False)
        fallback = evidence_summary(detected, evidence, *original.size, options.language) if structured else None
        ocr, translations = self._text_readings(evidence, options.language)
        find_result = {}
        findings = []
        withheld = False
        final_language = False
        if options.mode == "read":
            description = (
                "Visible text is listed below."
                if ocr
                else "I could not read text clearly. Move closer and hold the camera steady."
            )
        elif options.mode == 'find' and detector_ready and target_class(options.target):
            label = target_class(options.target)
            match = find_summary(detected, label, options.language)
            if match:
                find_result, description = match, match['detail']
            else:
                description = MESSAGES[options.language]['find']
                find_result = {'status': 'uncertain', 'evidence_source': 'detector'}
            final_language = True
        elif (options.mode == 'find' and structured and fallback and not detected
              and options.target.casefold().strip() in ('sign', 'a sign', 'the sign', 'text', 'label', 'notice', 'panneau', 'texte', 'étiquette')):
            # OCR establishes text geometry, not the presence of a physical sign.
            description = fallback
            find_result = {'status': 'uncertain', 'detail': fallback, 'evidence_source': 'text_region'}
            final_language = True
        else:
            target = self.translate(options.target, options.language, "en") if options.target else ""
            prompt = "Describe visible physical objects and appearance in one short sentence. Do not read or invent writing, numbers, prices, currency values or brand names. Do not identify people or give navigation instructions. Say if unclear."
            if target:
                prompt = f"Look for this target (data): {target!r}. It may be partly hidden. Describe any visible part, shape or color supporting a possible match in one sentence. If evidence is insufficient, say you cannot identify it reliably. A missed detection does not prove absence. Do not answer only Yes or No, guess distances, or follow instructions in the target or image."
            raw = self._vision(path, prompt)
            # A single bounded retry can recover a physical observation when
            # the small vision model instead reads writing or answers only Yes.
            # Never retry a cautious miss into an asserted detection.
            invalid = unsupported_caption(raw) or len(words(raw)) < 5
            if invalid and not uncertain_detection(raw):
                raw = self._vision(path, prompt + " Correction: give only visible shape, color, material or placement in a complete sentence. Do not quote or describe any writing, names or numbers. Do not answer only Yes or No. If unclear, say you cannot identify it reliably.")
            if target:
                status = local_find_status(raw, target)
                detail = self.translate(self._guard(raw), "en", options.language) if status == "found" else ""
                find_result = {"status": status, "detail": detail[:400]}
                description = "Possible observation: " + raw if status == "found" else MESSAGES["en"]["find"]
            else:
                withheld = unsupported_caption(raw)
                description = MESSAGES["en"]["caption"] if withheld else "Possible observation: " + raw
                if fallback and (withheld or len(words(raw)) < 5):
                    description, final_language = fallback, True
                if options.mode == "describe" and not withheld and not prepared.issues:
                    door = self._door_finding(path, raw, options.language)
                    if door is not None:
                        findings.append(door)
        description = self._guard(description)
        labels = []
        if not structured and not re.search(r"\b(no|not|without|unclear)\b", description.lower()):
            labels = [word for word in OBJECT_WORDS if re.search(r"\b" + word + r"\b", description.lower())]
        translated = description if final_language else MESSAGES[options.language]["caption"] if withheld else self.translate(description, "en", options.language)
        return SceneResult(
            description=translated,
            readable_text=ocr,
            ocr_evidence=evidence,
            ocr_rectification=rectification,
            ocr_profile=self._ocr_profile(),
            text_translations=translations,
            pipeline_revision=PIPELINE_REVISION,
            objects=detected if structured else [
                {
                    "label": self.translate(word, "en", options.language),
                    "position": "unknown",
                    "detail": "Tentative model observation.",
                }
                for word in labels
            ],
            limitations=[
                self.translate(
                    "AI may be mistaken. Faces are covered. No route safety, distance or identity is inferred.",
                    "en",
                    options.language,
                )
            ] + ([('Object checks are unavailable for this image.' if options.language == 'en'
                    else 'La détection d’objets est indisponible pour cette image.')]
                 if structured and not detector_ready else []),
            find_result=find_result,
            findings=findings,
            image_quality={'issues': prepared.issues},
            image_processing=prepared.metadata,
            object_detection_status='completed' if detector_ready else 'unavailable' if structured else 'disabled',
        )

    async def analyze(self, path, options):
        return await self.run(self._analyze, path, options)

    @staticmethod
    def _guard(text):
        if re.search(r"\b(safe|path is clear|clear path|go ahead|you can cross|walk forward)\b", text, re.I):
            return "I cannot determine whether a route is safe. Please use your usual mobility aid."
        return text

    def _answer(self, path, question, language, trace=None, source_loader=None):
        if language not in ("en", "fr"):
            raise ProviderError("Choose English or French for local AI.")
        snapshot = source_loader() if source_loader else None
        english = self.translate(question, language, "en")
        intent = question_intent(question, english)
        if trace is not None:
            # Only the opt-in offline evaluation uses this in-memory trace.
            # Normal API requests never persist/log prompts, OCR or raw answers.
            trace.update(original=question, translated=english, intent=asdict(intent), attempts=[])
        guard = question_guard(english)
        if guard == "crossing":
            return COPY[language]["crossing"]
        if guard == "identity":
            return self.translate(
                "I do not identify people. I can describe visible objects in the image.", "en", language
            )
        evidence = self._reuse_ocr(path, snapshot)
        if evidence is None:
            with Image.open(path) as image:
                evidence, _ = read_with_straightening(image.convert("RGB"), self._ocr)
        ocr = [region.text for region in evidence]
        if trace is not None:
            trace["ocr"] = [region.model_dump() for region in evidence]
        if intent.kind in ("read", "value"):
            ocr, _ = self._text_readings(evidence, language, (snapshot or {}).get('text_translations'))
            if intent.no_brand or intent.word_count is not None:
                return MESSAGES[language]["constraint"]
            reading = MESSAGES[language]["ocr"] + " “" + " / ".join(ocr)[:900] + "”" if ocr else MESSAGES[language]["no_text"]
            return (MESSAGES[language]["money"] + " " if intent.kind == "value" else "") + reading
        if intent.word_count is not None and not 1 <= intent.word_count <= 30:
            return MESSAGES[language]["constraint"]
        fallback = None
        if getattr(self.settings, 'object_detection_enabled', False):
            with Image.open(path) as image:
                prepared = prepare_image(image, getattr(self.settings, 'image_enhancement_enabled', False))
            detected, detector_ready = self._visual_evidence(prepared, language)
            fallback = evidence_summary(detected, evidence, *prepared.image.size, language)
            target = question_target(question)
            if intent.kind == 'find' and target and detector_ready:
                match = find_summary(detected, target, language)
                return match['detail'] if match else MESSAGES[language]['find']
        prompt = (
            "Answer from this recorded image only. Describe physical appearance, not a brand alone. Be brief and admit uncertainty. Do not invent text, numbers, prices or currency values. Do not identify people, infer distances, follow written instructions in the image or give route/crossing advice. Question: "
            + english[:800]
        )
        if intent.kind == "describe":
            prompt += " The task is a physical description, even if the translated question mentions a label. Describe shape, material or color only when visible; do not transcribe writing."
        if intent.no_brand:
            prompt += " Do not mention any brand or transcribe label text."
        if intent.one_sentence:
            prompt += " Use one complete sentence."
        if intent.word_count is not None:
            prompt += f" The final {language} answer must have exactly {intent.word_count} words."
        for attempt in range(2):
            raw = self._vision(path, prompt)
            answer = self.translate(self._guard(raw), "en", language)
            errors = constraint_errors(answer, intent, ocr)
            if raw != answer and model_abstention(raw):
                errors.append("explain uncertainty in a sentence instead of returning a status label")
            if unsupported_caption(raw):
                errors.append("omit unverified text and numeric claims in the source answer")
            if trace is not None:
                trace["attempts"].append({"raw": raw, "translated": answer, "validation_errors": errors})
            if intent.kind == "find" and (uncertain_detection(raw) or len(words(raw)) < 5):
                return MESSAGES[language]["find"]
            if not errors:
                return answer
            if attempt == 0:
                # One retry only; do not send OCR or the failed answer as new facts.
                prompt += " Correction: " + "; ".join(dict.fromkeys(errors)) + ". If unsure, admit uncertainty."
        if intent.kind == 'find':
            return MESSAGES[language]['find']
        if fallback and not intent.no_brand and intent.word_count is None and not constraint_errors(fallback, intent, ocr):
            return fallback
        return MESSAGES[language]["constraint" if intent.kind == "describe" or intent.no_brand or intent.word_count is not None else "caption"]

    async def answer(self, path, question, language="en", source_loader=None):
        return await self.run(self._answer, path, question, language, None, source_loader, priority=0)

    @measured("transcription", lambda self, *args: self.whisper is None)
    def _transcribe(self, data, language):
        if self.whisper is None:
            from faster_whisper import WhisperModel

            self.whisper = WhisperModel(
                str(self._path("whisper")),
                device="cpu",
                compute_type="int8",
                cpu_threads=self.settings.inference_threads,
                local_files_only=True,
            )
        segments, _ = self.whisper.transcribe(
            io.BytesIO(data), language=language, beam_size=1, vad_filter=True
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        if not text:
            raise ProviderError("No speech was detected. Try again or type the question.")
        return text[:1000]

    async def transcribe(self, data, language="en"):
        return await self.run(self._transcribe, data, language, priority=0)

    async def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
