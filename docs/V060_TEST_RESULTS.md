# v0.6.0 verification — 5 November 2026

Environment: Linux, Python 3.12.14, SQLite, Node's test runner and Chrome preview. The user deployment is Windows/Python 3.13 with Samsung Chrome; this report does not substitute for that device run.

| Check | Observed result | Evidence |
|---|---|---|
| Full backend suite | 174 passed, 1 failed because of the existing environment restriction | `audit/v060/backend-tests.xml` |
| Targeted backend checks after final audit-outcome adjustment | 45 passed | `audit/v060/targeted-backend-tests.xml` |
| Browser controller suite, including final page-exit request abort | 40 passed | `audit/v060/browser-controller-tests.txt` |
| JavaScript parsing | Passed `node --check backend/web/app.js` | Local command |
| API/model contract export | Completed without network calls | `contracts/` |
| Whitespace/diff check | Passed with the existing CRLF convention | `git -c core.whitespace=cr-at-eol diff --check` |

The full suite contains 175 cases: the previous 163 plus 9 retention/API/lifecycle cases and 3 timing-summary cases. Its one failure is `test_real_webrtc_sends_only_processed_video_and_stops_on_revoke`: `ifaddr.get_adapters()` calls `libc.getifaddrs`, which this execution environment rejects with `PermissionError: [Errno 1] Operation not permitted`. It fails while gathering network interfaces, before the peer connection starts. The test is retained and was not weakened or skipped. This is not an all-green backend result.

The targeted rerun covers retention, timing summaries, API behavior and audit regressions after discarded inference results were labeled explicitly. It does not rerun the blocked network test. The final page-exit abort change was covered by the controller suite after the browser inspection.

## New regression coverage

- Cleanup removes expired sources and files while inference is deliberately blocked; the late result cannot recreate a deleted row.
- A failing sweep retries; cancellation waits for its underlying thread; cleanup starts even with inference disabled.
- A simulated Windows file lock leaves a durable pending deletion and a later sweep removes it. This is a lock simulation, not a Windows filesystem test.
- Frame serialization and saved-frame responses preserve expiry; server clock metadata is present; speech expiry respects the shorter source deadline and saved language.
- Offline/stuck polling, device-clock rollback, stale clock responses and simulated sleep do not extend cached memory.
- Missing/invalid expiry is rejected; late images, mixed-duration image batches, late answers and late speech cannot restore expired content.
- Local expiry releases blob URLs and clears source/answer/question state; speech stops at its own deadline; unexpired cards preserve identity/focus.
- Page exit clears memory and aborts a pending answer; stale callbacks cannot restore it or leave busy controls stuck.
- Timing summaries separate errors, use deterministic percentile calculations, reject invalid timings and omit unexpected private fields/identifiers.

## Browser inspection

The actual production HTML/CSS/JS and API ran through a temporary synthetic fixture outside the release. It used labeled synthetic images, pre-seeded consented test rows and a disposable test token; no camera, private image, real microphone or inference model was used.

- At 390 CSS pixels, Memory rendered two frames with capture/expiry labels without horizontal overflow.
- At 320 CSS pixels with a doubled root font (36px), both Frames and Past questions remained within 320px; French history content was visible to the accessibility tree. This was a controlled font-size test, not OS/browser zoom or a complete screen-reader audit.
- At 1440 CSS pixels, Memory remained within 1440px with the new labels.
- A fixture control changed frame/question deadlines to eight seconds away, refreshed the data, then made subsequent requests fail. Before expiry, two frames and three questions remained. After expiry, the UI showed zero frames, zero questions and the expected empty states while the connection-error message remained. No successful poll was needed to clear them.

The fixture routes, test token and synthetic images are not shipped. The visual design and CSS remain those validated in v0.5.0; this batch adds expiry text and lifecycle behavior.

## Remaining acceptance

Real WebRTC on the user's LAN; Windows locked-file behavior; phone background/sleep and voice cancellation; screen readers/mobile keyboard; MySQL and Flutter; real local model latency, RAM, OCR/translation/retrieval accuracy; prolonged sessions and reconnects. No new model-speed or accuracy claim is made. Use `UPGRADE_V060_WINDOWS.md` for the next device checks.
