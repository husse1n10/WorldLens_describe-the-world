# v0.8.2 - object evidence and image enhancement

This update follows the Windows v0.8.1 baseline. That run recovered reading/memory behavior but still produced weak Find/Describe results on the reception sign. The new implementation adds independent object evidence and conservative image processing; it does not assert that every object or sign can now be recognized.

## Behavior

- **Object metadata in every mode:** a local, pinned OpenCV Zoo YOLOX-S model detects 80 COCO classes, including common objects outside the old 15-word caption list. Each possible detection stores a canonical class, localized English/French label, camera-relative position, normalized box, raw model score and model revision in the existing analysis JSON. No database migration is required.
- **Find common objects:** an exact supported object request can use sufficiently scored detector evidence and return a position. Qualifiers are retained: detecting a cup does not establish that it is the requested red cup. A missed detection remains uncertain and does not prove absence.
- **Unsupported signs:** COCO includes stop signs, but not generic signs or doors. For a generic sign request with accepted OCR geometry, the response can indicate where text appears while remaining uncertain about the physical sign. OCR words are never turned into evidence that a door/sign/object exists.
- **Describe fallback:** when the VLM produces unsupported writing/numbers or a bare caption, the existing bounded retry remains. If that still fails, a short description can use actual detector observations or bounded text geometry. Invented caption words do not enter the object evidence list.
- **Image enhancement:** bounded gamma adjustment, blended local contrast and mild unsharp masking operate on already face-covered copies in RAM. Flat inputs are unchanged. The stored protected image and OCR input remain unchanged. Source brightness/sharpness and the applied steps are retained as provenance. These operations cannot reconstruct hidden detail or guarantee deblurring.
- **Memory and UI:** real object labels remain searchable even when a Find request misses its target. Canonical labels support cross-language history search. The upload result and Memory show possible objects/positions and whether a visual copy was enhanced. Missing/failed object checks are reported as unavailable, not an empty verified scene. Settings shows model availability.
- **Existing boundaries:** consent, face covering, retention, source-bound questions, numeric withholding and no route-safety/identity assertions are retained. Model scores are not calibrated accuracy probabilities. The single bounded worker also handles object inference, with content-free stage timings.

`OBJECT_DETECTION_ENABLED` and `IMAGE_ENHANCEMENT_ENABLED` default to true. Existing `.env` files remain untouched. If the new model is missing or fails to load, reading remains available and object checks are marked unavailable. The offline update includes the new weights; fresh source installs obtain them through the model downloader. No additional Python package is required beyond the existing AI installation.

## Validation - 8 November 2026

| Check | Observed result |
|---|---|
| Full backend suite | 291 passed; one existing WebRTC integration failure before streaming assertions because this execution environment denies `getifaddrs` network-interface enumeration |
| Browser controllers | 68 passed |
| Ruff and JavaScript syntax | Passed |
| Actual protected-pixel object/enhancement run | 18 component cases: a published two-bird image and the five supplied generated signs, each in original, artificially darkened and softened variants |
| Positive object example | Both birds were returned in all three variants, with boxes and left/right positions |
| Supplied sign scenes | No COCO object labels were returned; this does not prove there were no objects, and generic sign identification is unsupported |
| Blank inputs | Actual model returned no detections for flat white and black images |
| Existing real Latin/Arabic OCR | All five generated-image readings were unchanged from the v0.8.1 component baseline |
| Source/metadata tests | Original OCR pixels and stored bytes preserved; object geometry/provenance validated; object labels/boxes round-trip through the database and remain searchable |
| Installer | Hash/syntax/path checks, backups, rollback, private-repository local ZIP installation and pinned bundled-model handling tested |

The public positive example is [Narsil/image_dummy/parrots.png](https://huggingface.co/datasets/Narsil/image_dummy/blob/main/parrots.png), also used in published Transformers examples. It and the five already known synthetic signs are development cases, not independent held-out data. Their artificial variants are correlated. No general accuracy percentage, end-to-end laptop speed guarantee or improvement in recognition accuracy is inferred from model scores or brightness/sharpness increases.

Evidence is under `audit/v082/`: backend results, browser-controller results, protected-pixel component observations and unchanged-OCR comparison. Component timing covers local OpenCV inference/preparation only, not a complete camera/voice request or the user's Windows laptop. Actual VLM/translation inference of v0.8.2 has not yet been run in the user's browser.

## Install and accept

Use [UPGRADE_V082_WINDOWS.md](../UPGRADE_V082_WINDOWS.md). After installing, verify the same five readings and source questions, Find/Describe transitions, a clear common object (such as a bottle/chair), an absent target, and a qualified target such as a red cup beside a blue cup. Confirm positions are relative to the image, rather than navigation instructions.

Still required for submission: phone/live dashboard and microphone/audible speech acceptance; screen-reader/mobile checks; physical Windows deletion; sustained performance measurements; held-out search/answer evaluation; real tester feedback; presentation and actual team contributions. Flutter/native packaging remains separately unverified.
