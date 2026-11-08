# Current status — v0.8.0, 7 November 2026

Use README, UPGRADE_V080_WINDOWS.md, V080_ARABIC_TEXT.md and V080_TEST_RESULTS.md as current entry points. The first optional Arabic camera-text implementation is complete, with measured limitations and opt-in installation. Real-camera and Windows/Samsung acceptance remain open. The actual assignment rubric is still needed for course-completion claims.

| Area | Current state | Remaining evidence/work |
|---|---|---|
| Saved-image testing | Upload JPEG/PNG/WebP without a camera, explicit image consent, protected results, sourced questions and expiry | Install updated browser assets and test in the Windows browser; see V080_IMAGE_UPLOAD.md |
| Arabic words/signs | Pinned local OCR + Arabic→English; existing English→French; two-crop agreement; separate raw/translated evidence; translated memory matching | Real phone cases, diverse fonts/angles/lighting, longer text, false readings, latency/RAM |
| Arabic numbers/mixed lines | Numeric Arabic-containing lines withheld; unstable readings rejected | Improve numeric and same-line Arabic/Latin recognition; handwriting unvalidated |
| Languages | UI, questions, microphone and speech remain English/French | Arabic UI/conversation/speech are outside the agreed scope |
| Browser | Live / Memory / Settings redesign, responsive controls and keyboard focus retained | Windows/Samsung, mobile keyboard and screen-reader acceptance |
| Memory | Saved questions, replay, expiry, frame choices and stable selected source | Real retrieval accuracy/threshold calibration |
| Stream | Existing WebRTC retained; earlier user LAN test passed | New device run, reconnects and long sessions |
| Privacy | Consent, face cover, independent cleanup, durable deletion retries, rolling retention; runtime telemetry opt-outs | Physical Windows deletion and broader face tests |
| CPU/progress | One job at a time, interactive priority, cancellation waits for CPU, OCR reuse, activity and timing reports | Cold/warm laptop latency and peak RAM with Arabic enabled |
| Existing OCR/descriptions | Prior text/numeric safeguards retained | Original camera cases; legacy Latin OCR also lost digits in generated tests |
| French/Find | Original-task routing, constraints, bounded retry, translated queries, cautious Find misses | Original bottle wording, voice and clear/occluded/absent target cases |
| Other deployments | Flutter, MySQL and optional cloud source retained | Separate validation; no newly verified APK, iOS or cloud release |

Next step: install the three updated browser assets using V080_IMAGE_UPLOAD.md, try the included non-personal image, then record consented real-photo, Windows/Samsung and original F01–F04 checks. The backend run has **241 passing tests and one WebRTC failure** caused by this environment's network-interface restriction; **62 browser-controller tests pass**. Real models on 13 generated images gave exact Arabic in 7/11 positive cases and 0/2 false Arabic negatives, in both output-language runs. This tiny development set is not a camera-accuracy estimate. Older reports remain historical evidence.
