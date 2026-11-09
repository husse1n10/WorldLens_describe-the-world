# Current status — v0.8.2, 8 November 2026

The assignment PDF is mapped in [ASSIGNMENT_REQUIREMENTS.md](ASSIGNMENT_REQUIREMENTS.md). The v0.8.2 code adds local YOLOX object metadata and original-preserving visual enhancement. It has 291 passing backend tests with one environment-blocked WebRTC test, 68 passing browser-controller tests, 18 actual object/enhancement component cases, and unchanged OCR readings on the five generated signs. See [V082_VISUAL_EVIDENCE.md](V082_VISUAL_EVIDENCE.md). Windows installation/acceptance of v0.8.2, final phone/accessibility checks, measured evaluation, feedback and submission materials remain open. The Flutter source is older and separately unverified.

Install using [UPGRADE_V082_WINDOWS.md](../UPGRADE_V082_WINDOWS.md). The [v0.8.1 Windows baseline](V081_WINDOWS_BASELINE.md) confirmed reading/memory fixes and exposed weak clear-sign Find/Describe behavior. YOLOX now supplies supported common-object evidence; generic signs/doors remain outside its vocabulary, with cautious text-location feedback instead of an invented physical detection.

Additional evaluation tooling now records speed, raw OCR error, recent-memory source quality and actual human judgments/feedback; see [EVALUATION_WORKFLOW.md](EVALUATION_WORKFLOW.md). The current full backend suite has **307 passing tests with the explicit synthetic loopback option**, including 15 new evaluator checks. The default WebRTC discovery path is still restricted here. This is separate from the earlier default 291-pass/one-blocked run, and does not establish phone acceptance. The new evaluator has not yet collected target-laptop quality/feedback results. Runtime source, the v0.8.2 offline update and the diagram are unchanged by this diagnostics-only work.

## Historical v0.8.0 snapshot

The table and counts below are retained as earlier development history. They are not the current v0.8.2 test totals or acceptance status.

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
