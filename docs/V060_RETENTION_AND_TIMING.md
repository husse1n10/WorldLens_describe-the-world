# v0.6.0 retention and timing — 5 November 2026

This batch completes the next retention-reliability slice of the improvement plan. It preserves the v0.5.0 visual design, CPU inference gate, model versions, dependencies and database schema. It does not claim faster model inference or completion of the plan's full performance evaluation.

## Independent cleanup

Previously, `run_worker` waited for `process_one` to return before running cleanup. A long local model call, including cancellation waiting for its CPU thread, could delay physical cleanup.

Application lifespan now owns two tasks: inference and retention. `run_cleanup` starts immediately, normally sleeps 60 seconds after each completed sweep, and retries an exception after 5 seconds. It uses existing lifecycle locking, removes expired frame/question rows, enforces the session frame cap, retries queued file deletions and checks old orphan images. A blocked inference job does not hold its scheduling gate. If inference finishes after cleanup removed the source, its result is discarded and the audit outcome says so.

Shutdown cancels both loops. Retention drains its current thread before database disposal and audit shutdown; cancelling an asyncio wait alone does not terminate file/database work. `create_app(start_worker=False)` disables inference only. `start_cleanup=False` is a test-only construction option for deterministic fixtures that explicitly call cleanup.

Access expiry and physical file removal are different events. API consent/expiry checks deny access before deletion completes. Locked files remain in `pending_deletions` and are retried. Cleanup is not a guaranteed 60-second physical-deletion SLA: locks, sweep duration, the 200-row expired-frame batch, database errors and backlogs can add delay. Nothing runs while the laptop server is stopped; the next startup immediately attempts cleanup. This is ordinary file deletion, not secure media erasure.

## Browser expiry and API additions

| Surface | Additive contract |
|---|---|
| Serialized analyses, including history and retrieval candidates | `expires_at`, UTC ISO timestamp or null for legacy records |
| `/speech-text` | Validated `text`, stored `language` when available, and `expires_at`; sourced speech uses the earlier of answer/source deadlines |
| HTTP responses | `X-Server-Time`, UTC ISO response-header time; existing `Cache-Control: no-store` retained |
| Database | Schema version 4 unchanged |

The browser requires a finite expiry before rendering a retained frame/question, presenting a new answer or speaking returned text. It uses the server clock plus elapsed time, combining monotonic elapsed time with wall-clock elapsed time to handle clock rollback and sleep. Later stale responses cannot move its estimate backward. Network transit and timer scheduling mean this is an estimate; server checks remain authoritative. A large forward device-clock change may conservatively clear memory early.

A one-second foreground timer removes expired cards, releases image URLs, clears selected sources/current answers and cancels associated speech independently of polling. Resume events recheck expiry. Page exit clears local memory, aborts pending requests and stops media; returning can retrieve still-authorized, unexpired memory, but does not restart the camera. Late image/answer/speech responses are checked again before presentation. Expiry labels show local wall-clock times.

This cannot remotely purge another disconnected browser immediately on revocation. Local Stop & delete clears that tab immediately; other clients learn revocation through API responses, or clear content at their known expiry while offline. Mobile suspension, installed speech voices and actual operating-system cleanup still require device acceptance.

Frame lifetime remains the configured interval from server admission, as in v0.5.0. Capture timestamps and retrieval ranking are unchanged. Bookmarking a frame does not extend its deadline. No-source answers expire from their own creation time; sourced answers inherit the source deadline.

## Performance evidence

New numeric audit durations cover background analysis (after claim through analysis, embedding and save) and cleanup sweeps. Existing request durations cover questions, transcription, admission and validated speech text. The summary command groups success and error samples separately and reports median, nearest-rank p95 and maximum duration. Discarded background results have their own group. Missing/invalid durations do not become zero-time samples.

The report exports aggregate allowlisted fields only. It does not include raw request identifiers, content, tokens, media or file paths. Repeated pending-file observations are not counted as distinct files. A missing sample remains null, not a fabricated measurement. The audit logs remain bounded by the existing rotation policy.

Run `python scripts/summarize_performance.py --log-dir logs` from `backend`. This reads the workload already recorded; it neither loads AI models nor initiates a test. HTTP frame-admission duration is not inference duration. Request timings include queueing where applicable; background analysis excludes queue wait. These values do not distinguish cold/warm loads, OCR, vision, translation, embedding or retrieval stages.

Still pending from the speed/retrieval plan: controlled real-image and voice datasets, cold/warm stage measurements with device/model revisions, safe OCR reuse, interactive scheduling between background jobs, top-1/top-3 retrieval evaluation with negative cases, and sustained Windows/Samsung testing. No synthetic timings in this release are presented as laptop performance or model-accuracy evidence.
