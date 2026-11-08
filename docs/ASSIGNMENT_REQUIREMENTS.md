# Assignment requirements and submission checklist

Assessment date: 8 November 2026. Source: the supplied two-page **Multimedia Database and Image Processing - Project Fall 2026 / 2027: An AI That Describes the World Out Loud** assignment. This checklist takes precedence over assumptions in older development plans.

This is a source-code and evidence review. The [Windows v0.8.1 baseline](V081_WINDOWS_BASELINE.md) exercised reading/memory fixes and exposed weak visual recognition. [v0.8.2](V082_VISUAL_EVIDENCE.md) now implements local object metadata and bounded visual enhancement; its final Windows/phone acceptance remains open. "Implemented" means code exists, not that accuracy or phone behavior is proven.

## Required system behavior

| Requirement | Current implementation | Status / remaining acceptance |
|---|---|---|
| Live video from a phone to the server | WebRTC browser publisher, Python aiortc receiver, protected WebRTC dashboard viewer | Implemented. Repeat phone-to-laptop test on the final patched version, including disconnect/reconnect. A saved-image upload does not establish this requirement. |
| Spoken questions and spoken answers | Whisper base/faster-whisper transcription; generated answers; browser/device speech synthesis | Implemented. Actual phone microphone, audible playback, interruption and English/French device voices need final acceptance. |
| Keep sharp, new, informative frames | FrameSelector checks mean brightness, Laplacian sharpness and change against the previous accepted frame; bounded inference and sampling | Basic quality/change selection implemented. Show accepted/rejected examples and inspect useful-frame coverage. Informativeness is a heuristic, not a measured semantic classifier. |
| Improve poor images | v0.8.2 applies bounded gamma, blended local contrast and mild sharpening to covered visual-analysis copies in RAM; original/OCR pixels are preserved | Implemented and measured on controlled dark/soft variants. Demonstrate on the final device and real scenes. This is not reconstruction of hidden detail or guaranteed deblurring. |
| Read signs and labels | RapidOCR; optional PP-OCRv5 Arabic; separate OCR evidence and translation provenance | Implemented with measured limitations. Test ordinary English/French signs, unreadable text and false readings. Arabic is an extra, agreed input feature; numeric Arabic lines remain withheld. |
| Spot objects and store object metadata | v0.8.2 runs a pinned YOLOX-S detector in every scan mode, storing canonical/localized labels, positions, normalized boxes, model scores and revision | Implemented for 80 COCO classes and tested with actual weights. Generic doors/signs are unsupported; scores are not accuracy probabilities and misses do not establish absence. Final-device/held-out evaluation remains open. |
| Multimedia database with images, text, objects and time | SQLite through SQLAlchemy; analyses contain image paths, capture times, OCR/results and CLIP vectors; image bytes are in media/; MySQL also supported | Storage structure implemented. Show a real completed record with corresponding file, OCR, object metadata and timestamp. The assignment does not specify MySQL or require image BLOBs inside SQL. |
| Find frames by time and meaning | Timestamped timeline, session/recent_seconds window, CLIP similarity plus OCR/caption/translated text, explicit frame selection | Implemented. Time lookup currently means a recent window or selecting a timestamped frame, not an arbitrary natural-language time parser. Measure search quality against human-labeled relevant frames and include no-match/ambiguous cases. |
| Short answers grounded in the camera evidence | VLM questions use the selected protected source image; reading questions use OCR; replies include source/time; unsupported reading subjects are rejected | Implemented with known recognition limitations. Evaluate correct answers, factual errors and abstentions separately on held-out scenes. The targeted Windows run confirmed reading but Find/Describe still declined the clear reception-sign case. |
| Admit uncertainty and never assure route safety | Local route/crossing guards, uncertain Find responses, no-evidence answers, source expiry and ambiguity handling | Safeguards implemented; not a proof that every possible generated phrase is caught. Demonstrate negative and uncertain examples in both supported answer languages. |
| At least two languages | Local question/answer flow supports English and French; optional Arabic camera text is translated into those languages | English/French satisfy the language choice in the brief. Arabic conversation, an Arabic UI and Arabic speech are not required to meet this item. Verify real voice and answer flows in both chosen languages. |
| Accessible mobile app plus web dashboard | Responsive phone web app with labels, status announcements, large text and keyboard focus; separate dashboard role. Flutter/Dart client source retains the older v0.4 implementation | Mobile web and dashboard exist. Perform screen-reader, text-size and touch acceptance. The brief says mobile app without specifying native packaging: do not assume an unverified Flutter source tree or phone browser alone settles the instructor's expected mobile deliverable. Validate/update the Android client if a native app is expected. |
| Dashboard live status, stream, stored-frame timeline and past Q&A | /dashboard provides the viewer role; Live/Memory/Settings show stream/status, recent frames, questions and answers | Implemented. Demonstrate the final phone stream on a separate laptop dashboard with matching timestamps. |
| No face recognition; consenting test participants; minimal retention and old-frame deletion | Consent gate; YuNet face detection for covering only; rolling retention; revoke/delete; durable file-deletion retries | Implemented. Face detection is not identity recognition. Final Windows physical-file deletion and real face-covering acceptance remain open. Do not infer consent from camera permission alone. |

## Required submission items

| Deliverable | Current evidence | Remaining work |
|---|---|---|
| Code in Git plus README | Private GitHub repository, setup instructions, tests and draft v0.8.1 fix PR | Accept the patched runtime, make the submitted revision explicit and reconcile the README/status with the final delivered client. Ensure assessors can access the repository. |
| Short presentation | One-page architecture image/PDF is prepared | Build a short deck covering design, stack, what was built, results/limitations and lessons learned. A diagram is useful material but is not the entire requested presentation. |
| Test results: speed | Timing instrumentation and cold/warm summarizer; older model smoke timings | Record final target-laptop end-to-end measurements, including cold/warm state, sample count, failures and median/p95. Old synthetic component timings are not a final live-demo benchmark. |
| Test results: search quality | Retrieval regression tests and small real-CLIP smoke evidence | Use a labeled set of recorded frames/questions and report correct source retrieval, misses, ambiguous choices and no-match behavior. Automated pass counts are not retrieval accuracy. |
| Test results: answer accuracy | Five synthetic-photo testing, generated OCR cases and policy tests | Evaluate the final revision on consented held-out scenes with human ground truth. Report correct/incorrect/abstained outcomes and OCR errors with denominators. Existing generated images are development cases, not a general accuracy score. |
| Test results: feedback | No documented participant feedback found in the inspected release evidence | Collect actual feedback from consenting testers, record the tested tasks and summarize usability issues. Do not invent participant names, ratings or quotes. |
| Live demo and questions for each member | Components and demo routes exist | Rehearse the complete stream -> remember -> spoken question -> retrieved evidence -> spoken answer workflow on the final devices, then deletion. Each member must be able to explain their contribution and the system. |
| Team responsibilities | No completed authorship/contribution table found | Record who actually developed, integrated, tested and documented each area. Do not guess contributions from names or assign historical authorship retroactively. |

## Bonus items

- **Unprompted warnings:** structured alert/presentation code exists, but the current local analyzer does not populate the rich findings needed to prove automatic closed-door warnings. Treat as unverified, not completed. Finish required behavior first.
- **Dark/blur enhancement:** implemented in v0.8.2 with original-preserving, non-generative preprocessing and controlled comparisons. It addresses the objective/bonus overlap; final camera and device evaluation remains open.

## Completion order

1. Install v0.8.2 and repeat the Windows baseline plus common-object and qualified/absent-target tests. Preserve the existing environment and downloaded weights.
2. Validate the enhancement/object metadata on real consented scenes and verify the selected mobile delivery against the brief.
3. Run final phone, voice, dashboard, accessibility, consent and deletion acceptance with both English and French flows.
4. Produce measured speed/search/answer results and actual tester feedback on the final revision.
5. Finish the presentation, real team-responsibility table, repository handoff and live-demo rehearsal.

Existing v0.8.1 engineering evidence: 264 backend tests passed, with one WebRTC test blocked before streaming assertions by network-interface permissions in the execution environment; 64 browser-controller tests passed. These results are recorded in V081_FIXES.md and do not complete physical-device acceptance or the assignment's accuracy/feedback deliverables.
