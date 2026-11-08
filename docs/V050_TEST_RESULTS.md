# v0.5.0 validation — 4 November 2026

This release implements the browser redesign on top of v0.4.2. It is ready for Windows/Samsung acceptance testing. These results do not certify model accuracy, complete accessibility, or real-device streaming.

## Automated checks

| Check | Result | Evidence |
|---|---|---|
| Full backend suite | 162 passed, 1 failed because of an environment restriction | `audit/v050/backend-tests.xml` |
| Final targeted backend migration/browser-route regressions | 15 passed, real-WebRTC case deselected | `audit/v050/targeted-backend-tests.xml` |
| JavaScript controller suite | 28 passed | `audit/v050/browser-controller-tests.txt` |
| JavaScript syntax | Passed | `node --check backend/web/app.js` |
| API contract export | Completed; API release 0.5.0, existing schema retained | `contracts/` |

The full backend suite ran before the release-string update. The targeted checks ran afterward. Backend business logic, model dependencies and database tables did not change in this release.

The WebRTC failure is the same environment block recorded for v0.4.2: `ifaddr.get_adapters()` calls `libc.getifaddrs`, which raises `PermissionError: [Errno 1] Operation not permitted` before a connection can be established. The test was not removed, weakened, or counted as passing.

The 28 controller tests include the previous 7 question-history regressions plus navigation/focus, keyed frame and question updates, image URL cleanup, late image and answer rejection, consent decisions, deletion retry protection, voice preferences, microphone setup failures, delayed microphone grants, selected-frame requests, and connection/session-list failures. They use a small DOM/media adapter and do not simulate rendering or physical speech quality.

## Rendered browser checks

Used Chromium with the actual app HTML, CSS and JavaScript. A separate, temporary fixture provided clearly labelled synthetic images/questions and an isolated demo backend. No real people, camera footage, or user credentials were used. The fixture and its public test state are not part of the release.

| Viewport / type scale | Observed result |
|---|---|
| 320px, normal text | Live, Memory and Settings had no horizontal page overflow |
| 320px, doubled root font | All three screens fit; Memory controls wrap; camera placeholder expands without clipping |
| 390px, normal text | Phone composition and bottom navigation inspected; frame selection and French question/history flow exercised |
| 768px, normal and doubled root font | All three screens had no horizontal page overflow; enlarged navigation reflows |
| 1440px, normal and doubled root font | All three screens had no horizontal page overflow |
| Built-in Larger text preference | Root font changed to 20px on desktop; no horizontal overflow |

Doubled-type checks used a controlled fixture with a 36px root on phones / 32px on desktop, not an OS magnifier or a physical mobile browser zoom test. The final design was visually inspected and a preview captured.

A selected synthetic frame opened Live with the timestamp and focused question field. A French question received the backend's explicit French **demo** response and appeared in Past questions with its evidence time. Both image-backed and no-matching-image history entries rendered. Keyboard Enter navigation and the Larger text checkbox were exercised. These validate wiring and presentation, not vision or translation accuracy.

Two rendering issues found during review were corrected: enlarged Memory buttons overflowing on a narrow phone, and enlarged tablet navigation splitting words. The camera-off placeholder now grows with its text instead of clipping it. A controller correction restores Ask focus after a completed keyboard submission if focus was lost to the document body.

## Still required

- Windows 11 / Python 3.13.13 / Samsung Chrome on the user's trusted HTTPS LAN.
- Real publisher/viewer WebRTC, device camera permission, disconnect/reconnect, and longer sessions.
- Physical microphone recording, transcription, device voices, Stop voice, and Android soft-keyboard behavior.
- Screen-reader acceptance, actual browser/OS zoom and contrast preferences. No complete accessibility conformance claim is made.
- The original F01–F04 camera cases, model accuracy, numerical OCR and French instruction acceptance.
- New Flutter, live MySQL, iOS and optional cloud deployment validation.

Use `UPGRADE_V050_WINDOWS.md` for the install and focused device checklist. Earlier OCR benchmarks and reliability results remain in `V042_TEST_RESULTS.md`; no OCR engine or inference model was changed here.
