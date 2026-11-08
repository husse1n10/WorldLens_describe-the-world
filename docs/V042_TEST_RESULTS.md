# v0.4.2 reliability safeguards — 3 November 2026

Starting point: the completed v0.4.1 release, copied into a separate working folder. This patch addresses F01/F02/F04 code paths and retains F03. A wording guard does not make a vision model accurate.

## Change and acceptance status

| Issue | Implemented behavior | Still needed |
|---|---|---|
| F01 | Local/Hugging Face captions with recognized numerical or printed-text claims are withheld. Read/value requests use separate OCR; value requests decline to establish denomination or monetary value. Accepted OCR regions retain text, score, box and engine version. | Real banknote/sign/unclear-print tests; lexical guards cannot catch every hallucination. |
| F02 | Original-request task routing; final-language word/sentence count and brand-exclusion checks; one bounded retry, then an explicit failure response. | Original bottle prompts with real vision and translation models; count successes and abstentions separately. |
| F04 | Bare Yes/No and ambiguous misses do not establish local matches. Cautious deterministic Find wording replaces conflicting negative prose in display and speech. | Real clear/occluded/absent-target recall and false-positive measurement. No improved detection-recall claim is made. |
| F03 | Session question history, replay, expiry and revocation remain included. French sourced-answer replay uses a French introduction. | Windows/Samsung acceptance. |

No-brand descriptions use conservative generic vocabulary and reject detected label names. Valid descriptions may also be rejected. The app does not blindly truncate answers to manufacture the requested word count; an inability to follow the constraint is reported as an abstention.

Default OCR remains `rapidocr-onnxruntime==1.2.3`. Requirements and model downloads are unchanged. The extra RapidOCR adapter is used by the offline comparison script and is not automatically selected by the app. Remote model output cannot assert measured OCR metadata: those fields are stripped. F01/F02 local safeguards also cover the existing Hugging Face path through LocalModels; the separate remote API provider's general answer quality remains unvalidated.

## Validation

| Check | Result |
|---|---|
| Full backend suite | **162 passed, 1 failed**; includes **43 new reliability regressions** |
| Browser-controller tests | **7 passed**, using DOM/speech stubs |
| Backend lint / browser JavaScript syntax | **Passed** |
| API/schema export | **Passed**, v0.4.2 contracts regenerated |
| Diagnostic command entry points | Both `--help` commands passed; real vision/translation tracing still needs the installed local models |
| New tests | Text/value guards; original French intent; brand-only replies; final-language constraints; bounded retries; Find uncertainty across display/speech; OCR regions; storage/deletion; French replay; rejection of fabricated remote OCR metadata |

Full-suite command: `python -m pytest -q --junitxml=../docs/audit/v042/backend-tests.xml`. The retained XML contains per-test results.

The failing test is `test_real_webrtc_sends_only_processed_video_and_stops_on_revoke`. It fails in `ifaddr.getifaddrs` with `PermissionError: [Errno 1] Operation not permitted`, before establishing a connection. This environment cannot enumerate the needed network interfaces. The test was not removed or weakened; real WebRTC remains a device acceptance check. This is not an all-green full-suite result.

An earlier focused run caught removal of the synthetic-demo label in Find descriptions. That regression was corrected, and the demo label remains in both display and speech. The browser tests are controller tests, not a rendered-browser or actual voice test. Tests ran on Linux/Python 3.12.14 with temporary SQLite and controlled inference stubs. Starlette/httpx and SQLite datetime-adapter deprecation warnings were reported.

## Real OCR comparison

The repeatable script draws 11 generated development images: clear 10/20, a decimal total, a room number, a brand label, EAU, STOP, small digits, a rotated total, blurred digits and a blank image. It keeps images/filtering constant. Exact match compares space-joined output with expected text, ignoring letter case only. The blank case correctly returning no text counts as one of 11.

| Engine tested in isolation | Exact matches | Abstentions on nonblank cases | Remaining error examples |
|---|---:|---:|---|
| rapidocr-onnxruntime 1.2.3 (default) | 5/11 | 3 | Duplicate digit fragments in TOTAL 27.5$ and EXIT 204; rotated text wrong |
| rapidocr-onnxruntime 1.4.4 (comparison only) | 10/11 | 0 | Rotated total wrong; package metadata excludes Python 3.13 |
| rapidocr 3.10.0 (comparison only) | 10/11 | 0 | TOTAL 27.5$ returned as TOTAL 2 and 27.5$ |

These are small, generated development cases, not a held-out camera dataset or original report images. Do not call these fractions general OCR accuracy. High scores occurred on wrong text, so scores are stored as engine metadata, never as probabilities of correctness. Raw output, scores and regions are included in `docs/audit/v042/ocr-123.json`, `ocr-144.json`, and `ocr-310.json`. The initial three-case check is also retained.

Comparison environment: Linux/Python 3.12.14, Pillow 11.2.1, ONNX Runtime 1.31.1. Vision, CLIP, Whisper and French translation weights were not rerun. JSON timings do not establish user-laptop latency. A Windows/Python 3.13 dependency dry run for RapidOCR 3.10.0 completed, but this is not a Windows installation/inference test. Engine adoption still needs broader evaluation and handling of OpenCV package variants; no such dependency upgrade is included in this patch.

Primary package references: [RapidOCR 1.2.3](https://pypi.org/project/rapidocr-onnxruntime/1.2.3/), [RapidOCR 1.4.4](https://pypi.org/project/rapidocr-onnxruntime/1.4.4/), [RapidOCR 3.10.0](https://pypi.org/project/rapidocr/3.10.0/). Comparisons used installed packages, not only documentation.

## Release limits

- Original camera frames were not available. Automated tests reconstruct failure patterns with controlled outputs; actual visual accuracy remains unaccepted.
- Windows/Samsung, real speech/camera recovery, MySQL, native Flutter builds and optional cloud hosting have not been newly accepted here. No APK is supplied.
- Full Arabic support and the visual redesign remain later milestones. Existing Arabic response strings do not establish Arabic OCR/model support.
- Captions may still be wrong about objects, colors or context. Text/numeric rules are conservative lexical checks, not a universal factual verifier. OCR remains fallible.
- Existing stored results are not rewritten. Test fresh frames; previous records continue under their retention policy.
- Follow `UPGRADE_V042_WINDOWS.md`. Do not mark F01/F02/F04 closed until corresponding real-model checks are recorded.
