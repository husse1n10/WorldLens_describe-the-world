# v0.8.0 verification — 7 November 2026

Environment: Linux, Python 3.12.14, SQLite and Node's test runner. Optional model evaluation used CPU Torch 2.14.1, Transformers 5.19.0, RapidOCR 3.10.0, ONNX Runtime 1.31.1 and python-bidi 0.6.7. Target deployment remains Windows 11/Python 3.13 and Samsung Chrome; it was not exercised here.

| Check | Observed result | Evidence |
|---|---|---|
| Full backend suite | 234 passed, 1 failed at the existing environment restriction; no skips | `audit/v080/backend.xml`, `audit/v080/backend.txt` |
| Browser-controller suite | 46 passed | `audit/v080/browser-controller.txt` |
| Real Arabic OCR + English | 7/11 exact Arabic positives; 0/2 false Arabic negatives | `audit/v080/arabic-en.json` |
| Real Arabic OCR + French | Same 13 images: 7/11 exact Arabic positives; 0/2 false Arabic negatives | `audit/v080/arabic-fr.json` |
| Dependency consistency | 89 installed packages compatible | `uv pip check` in the evaluation environment |
| JavaScript parsing / contract export / whitespace | Passed; three contracts regenerated | `node --check`, export script, CRLF-aware `git diff --check` |

The backend suite contains 235 cases. `test_real_webrtc_sends_only_processed_video_and_stops_on_revoke` fails in `ifaddr.get_adapters()` because `libc.getifaddrs` returns `PermissionError: [Errno 1] Operation not permitted`, before establishing a peer connection. The test remains intact. This is not an all-green result and does not verify phone-to-laptop streaming.

## New regression coverage

- Arabic line grouping, separate Latin text, suppression of overlapping legacy guesses, and two-crop disagreement.
- Number/script/prohibition translation checks, uncertainty, and Arabic numeric lines withheld before translation and excluded from Arabic OCR lexical matching.
- Source-bound translated evidence, English/French display, meaning/translation questions routed through OCR, and rejection of Arabic answer language.
- OCR reuse checks for Arabic model revision and OCR profile; cached meanings cannot transfer to unrelated text.
- Translated memory matches distinguished from direct OCR, with unrelated provenance rejected.
- Invalid model downloads cannot replace existing files. Missing Arabic translation models report the explicit optional download command.
- Telemetry opt-outs precede runtime imports. Translated answers reach the speech endpoint and lose access when their source expires.

Earlier pipeline-version assertions use the current revision constant. Prior numeric/wording safeguards remain. No WebRTC test was removed or weakened.

## Real models and remaining acceptance

Generated-image evaluation exercised real Arabic OCR, local Arabic→English translation and the existing English→French model. It did not use the camera, CLIP, visual description model, microphone, UI or database. The two language runs use the same known development cases, not independent held-out data. Raw numeric recognition errors remain even though final output withholds them. See [V080_ARABIC_TEXT.md](V080_ARABIC_TEXT.md) for readings, translation weaknesses and reproduction.

No new browser visual inspection was needed: the only browser asset change is the release version label, and all 46 controller tests passed. v0.7 screenshots remain historical evidence. Model evaluation used predownloaded weights with Hugging Face offline mode and telemetry opt-outs; no packet-level audit is claimed.

Follow [UPGRADE_V080_WINDOWS.md](../UPGRADE_V080_WINDOWS.md): real Arabic camera cases checked by an Arabic reader; English/French regressions; streaming/reconnects; microphone/speech; background behavior; physical Windows deletion; keyboard/screen readers; local latency/RAM; and the original F01–F04 cases. Flutter, MySQL and optional hosting require separate validation. No new APK, iOS build, cloud deployment or general Arabic accuracy claim is made.
