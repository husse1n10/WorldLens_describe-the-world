# v0.7.0 verification — 7 November 2026

Environment: Linux, Python 3.12.14, SQLite, Node's test runner and Chrome preview. Target deployment remains Windows/Python 3.13 and Samsung Chrome. The important code changes in this batch are complete; target-device and real-model acceptance is not complete.

| Check | Observed result | Evidence |
|---|---|---|
| Full backend suite | 205 passed, 1 failed at the existing environment restriction | `audit/v070/backend.xml`, `audit/v070/backend.txt` |
| Browser-controller suite | 46 passed | `audit/v070/browser-controller.txt` |
| JavaScript parsing | Passed | `node --check backend/web/app.js` |
| Contract export | Completed without network calls; OpenAPI version updated, scene schemas unchanged | `contracts/` |
| Diff whitespace | Passed with existing CRLF convention | `git -c core.whitespace=cr-at-eol diff --check` |

The full backend suite contains 206 cases and no skipped cases. `test_real_webrtc_sends_only_processed_video_and_stops_on_revoke` fails in `ifaddr.get_adapters()` because `libc.getifaddrs` returns `PermissionError: [Errno 1] Operation not permitted` here, before establishing the peer connection. The test remains intact. This is not an all-green backend result and does not verify streaming on the user's LAN.

## New regression coverage

- Interactive work precedes queued background work, including the retrieval/answer gap. Repeated cancellation waits for underlying CPU work; cancelled waiters and observer failures do not block later model work.
- Eligible questions reuse stored OCR. Stale pipeline/engine metadata, malformed regions, empty evidence and low scores fall back to OCR. Expired/changed source bytes fail closed; permission is rechecked after waiting.
- Original/translated French queries, separate OCR/caption overlap, unrelated text, unsupported Find claims, bad vectors, model mismatches, future/expired/other-session frames and duplicate images are covered.
- Ambiguity saves a choice message without answer inference; an explicit choice then answers from its frame. Revocation during retrieval prevents candidate/history disclosure.
- Stage status/timings omit private content and no-op translation. Cold/warm/error distributions and verified reuse counts exclude unexpected private fields.
- Browser choices use literal text, send the selected source, expire outside the thumbnail window and clear on session cleanup. A removed source clears selection on 404. Stage status and stale-response guards are covered.

Two older fixtures were corrected: retrieval now supplies actual stored caption/OCR matching its search text, and thumbnail-window removal no longer stands in for source expiry. The expiry assertion still advances the clock and checks that selection clears.

## Browser inspection

Production HTML/CSS/JS and the API ran with an isolated synthetic fixture: two labeled cup images, a disposable demo token and pre-seeded allowed test rows. No camera, microphone, real model or personal image was used. Fixture routes and data are outside the release.

- A broad cup question produced two choices and the selection-needed message.
- Selecting a choice and asking again used its frame and capture timestamp. History distinguished the choice message from the subsequent sourced demo response.
- The chooser fit 390px and 1440px viewports without horizontal overflow. At 320px with doubled root font (36px), the page and candidate buttons also fit. This is a controlled font-size check, not a full OS/browser-zoom or screen-reader audit.
- Keyboard Tab reached a candidate button with a visible focus ring.
- Cramped question buttons were corrected with a grid that stacks them when needed. At 390px the Ask button's content fit its width. The final controller rerun covers the later suppression of redundant status live-region updates; no visual structure changed after inspection.

## Remaining acceptance

Follow `UPGRADE_V070_WINDOWS.md`: real streaming/reconnects; microphone/speech; phone sleep/background behavior; physical Windows deletion; screen readers/mobile keyboard; local cold/warm latency and RAM; original camera cases and broader OCR, translation, Find and retrieval accuracy. Flutter, MySQL and optional hosting need separate validation if required by the course. No Arabic support, APK, new AI weights or new device/model benchmark is claimed.
