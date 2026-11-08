# v0.8.0 Arabic camera text

The agreed scope is to understand Arabic writing seen by the camera and answer in English/French. This first implementation is optional and experimental, aimed at clear printed words/signs. It adds no Arabic UI, questions, microphone language or speech, and does not make the visual model broadly Arabic-capable.

## Local processing

Protected, sampled frames enter the existing single inference worker. With `ARABIC_TEXT_ENABLED=true`, a multilingual PP-OCRv5 mobile detector groups nearby line fragments, and an Arabic PP-OCRv5 mobile recognizer reads each crop. Two padding variants must agree apart from whitespace, both above the 0.80 engine-score threshold. Scores are not calibrated probabilities. Unstable Arabic regions suppress overlapping legacy OCR to avoid showing unrelated Latin/Chinese guesses. Separate Latin regions retain the existing recognizer.

Accepted Arabic text is translated locally using `Helsinki-NLP/opus-mt-ar-en`; French output uses the existing English→French model afterward. Original Arabic, score, coordinates and model revision remain separate from translated display text. OCR text is translation input, not an instruction appended to a vision prompt. Read/translate/meaning-of-sign questions use this text path.

English/French words can help memory retrieval, with `translated_overlap` tracked separately from literal `ocr_overlap`. Translations must belong to matching accepted Arabic evidence and the pinned translation revision. Provenance does not establish semantic truth. OCR reuse still checks consent, expiry, protected-image hash, pipeline revision, OCR profile and engine/model version. Changing the flag or using an older snapshot triggers fresh OCR for read questions.

Weights are downloaded explicitly; no training or paid API is required. Arabic OCR uses checked SHA-256 hashes; translation uses a fixed repository revision and local-only runtime loading. The app sets ONNX Runtime and Hugging Face telemetry opt-outs before importing runtimes and also calls the ONNX disable API. This configures documented opt-outs; it is not a packet-level audit of every dependency.

| Component | Pinned implementation |
|---|---|
| OCR runtime | RapidOCR 3.10.0, ONNX Runtime 1.31.1, python-bidi 0.6.7 |
| Detector | PP-OCRv5 mobile; SHA-256 `4d97c44a20d30a81aad087d6a396b08f786c4635742afc391f6621f5c6ae78ae` |
| Arabic recognizer | PP-OCRv5 mobile; SHA-256 `c1192e632d0baa9146ae5b756a0e635e3dc63c1733737ebfd1629e87144e9295` |
| Arabic→English | `Helsinki-NLP/opus-mt-ar-en`, revision `c5b2a50db78d6be98ae207223f8d4f63bc7a0ff1` |
| OCR revision | `ppocrv5-ar-c1192e63-det-4d97c44a-lines2` |
| Evidence pipeline | `evidence-0.8.0` |

## Measured development cases

Real OCR and translation ran on 13 generated images: 11 Arabic-positive cases and 2 negative cases, using Noto Sans Arabic and DejaVu Sans. The same images were processed for English and French; these are not 26 independent samples. Final exact Arabic recognition was **7/11**, with Arabic falsely reported in **0/2** negative cases. This tiny, known development set is not a camera-accuracy estimate or held-out benchmark.

| Case | Observed final behavior |
|---|---|
| `ممنوع الدخول` | Exact Arabic; “No access.” / “Pas d'accès.” |
| `خروج` | Exact Arabic; “Out.” / “Dehors.” — less natural than “Exit” / “Sortie” for a sign |
| `صيدلية` | Exact Arabic; “Pharmacy.” / “Pharmacie.” |
| `مخرج الطوارئ` | Exact Arabic; “Emergency exit.” / “Sortie de secours.” |
| `ممنوع التدخين` | Exact Arabic; “No smoking.” / “Ne fumez pas.” |
| Smaller printed no-entry sign | Exact Arabic in this sample; no minimum-size claim |
| Separate Arabic/Latin lines | Arabic correct; legacy Latin OCR returned `OPEN` from `OPEN 24` |
| `غرفة ٢٠٤` | Raw OCR dropped zero (`غرفة ٢٤`); numeric warning, no translation |
| `السعر ٥٠٠٠ ليرة` | Raw OCR dropped a zero (`السعر٥٠٠ ليرة`); numeric warning, no translation |
| Same-line Arabic + English | Two-crop guard rejected the line |
| Blurred no-entry sign | Two-crop guard rejected the line |
| Latin-only / blank | No Arabic accepted; legacy Latin `OPEN 24` again lost its number |

Earlier development observed a blurred-sign mistranslation and stable digit errors. Agreement rejected the blurred sample but did not fix missing zeros. This release therefore withholds Arabic-containing OCR lines with decimal digits from display translation and Arabic OCR lexical matching, while retaining raw evidence. Isolated digits without Arabic letters are not classified as Arabic text and retain existing OCR limitations. This guard cannot guarantee detection of numbers lost completely during OCR or mistakes in spelled-out numbers.

Translation checks reject empty output, remaining Arabic letters, changed digit groups and obvious dropped prohibition words. Fluent but incorrect meanings can still pass. Do not infer navigation or safety decisions from translated signs. Display labels translations as potentially erroneous.

The final raw reports are `audit/v080/arabic-en.json` and `arabic-fr.json`. Per-case times are uncontrolled CPU development measurements with loading and other work, not laptop latency/RAM benchmarks. No personal camera images were used.

## Reproduce

From the project root, with the AI/Arabic dependencies and models installed:

```powershell
backend\.venv\Scripts\python backend/scripts/evaluate_arabic.py --model-cache backend/models-cache --font C:/Windows/Fonts/tahoma.ttf --language en --output arabic-en-local.json
backend\.venv\Scripts\python backend/scripts/evaluate_arabic.py --model-cache backend/models-cache --font C:/Windows/Fonts/tahoma.ttf --language fr --output arabic-fr-local.json
```

The font must be installed. The generator now selects RAQM when Pillow provides it; otherwise it uses arabic-reshaper 3.0.1 plus python-bidi 0.6.7 with Pillow BASIC layout. Install the updated `backend/requirements-arabic.txt` for this fallback. `--renderer basic` forces that path for regression checks even on a RAQM-capable system. Reports identify `text_renderer` and fallback package versions. Renderers and fonts change test pixels, so scores need not match the original RAQM/Noto Sans Arabic development results. The original recorded model run used Linux font paths; these Windows commands are not claimed to have been run. The script creates/removes generated images and saves JSON; it does not exercise a camera, database, CLIP or the visual model. Real phone tests, diverse fonts/angles/lighting, longer text, handwriting and broader negative examples remain necessary.

For the mixed Arabic/English line, choose a `--font` that covers both scripts, such as Tahoma on Windows or DejaVu Sans on Linux. `--latin-font` applies only to entirely non-Arabic lines. Inspection during the Windows compatibility fix found that the original Noto Sans Arabic font rendered the Latin part of the mixed line as missing-glyph boxes. That original case cannot isolate mixed-script OCR quality. Its raw report is preserved; use an appropriate font for new evaluations.

References: [RapidOCR model list](https://rapidai.github.io/RapidOCRDocs/main/en/model_list/), [Arabic→English model card](https://huggingface.co/Helsinki-NLP/opus-mt-ar-en), [ONNX privacy documentation](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md), [Python telemetry API](https://onnxruntime.ai/docs/api/python/api_summary.html). Exact model URLs/hashes are in `backend/model-revisions.json`. Weights are excluded from the ZIP; review publisher licenses when redistributing them.
